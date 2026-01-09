import pandas as pd
import re
import google.generativeai as genai
from neo4j import GraphDatabase
import time
import json # 記得要 import json
import toml 
import time
# ==========================================
# 1. 設定區 (請確認已填入正確資訊)
# ==========================================
secrets = toml.load(".streamlit/secrets.toml")
NEO4J_URI = secrets["NEO4J_URI"]
NEO4J_AUTH = ("neo4j",  secrets["NEO4J_PASSWORD"])
GOOGLE_API_KEY = secrets["GOOGLE_API_KEY"]   
CSV_FILE = "pdf_cases_demand - 工作表1.csv"

genai.configure(api_key=GOOGLE_API_KEY)

# ==========================================
# 2. 精細文本解析器 (Chunking by LLM)
# ==========================================

# 設定 JSON schema 告訴 AI 你要什麼格式
extraction_prompt_template = """
請分析以下保險評議案例的摘要文字，並提取出關鍵資訊，輸出為純 JSON 格式。
如果某個欄位找不到資訊，請填入空字串或空陣列。

【需要提取的欄位】：
1. "outcome_raw": 判決的主文或結論。
2. "argument_text": 申請人的完整主張文字。
3. "issue_text": 本案的爭議點（爭點）完整文字。
4. "reasoning_text": 判斷理由或顧問醫師意見的完整文字。
5. "diseases": (陣列) 提到過的疾病名稱。
6. "treatments": (陣列) 提到過的手術或治療名稱。
7. "laws": (陣列) 引用的法條。

【摘要文字】：
{summary_text}
"""

# ==========================================
# 2. 精細文本解析器 (含自動重試機制)
# ==========================================
def parse_with_llm(summary_text):
    # 防呆：內容太短不處理
    if pd.isna(summary_text) or len(str(summary_text)) < 10:
        return None
    time.sleep(15)  # 主動先睡 15 秒，避免連續請求太快
    # 設定重試參數
    max_retries = 5       # 最多重試 5 次
    base_wait_time = 15   # 基礎等待秒數 (每次失敗至少等 15 秒)
    
    for attempt in range(max_retries):
        try:
            # 呼叫 Gemini
            prompt = extraction_prompt_template.format(summary_text=summary_text)
            
            # 使用 2.5-flash 模型
            response = genai.GenerativeModel("models/gemini-2.5-flash").generate_content(
                prompt,
                generation_config={"response_mime_type": "application/json"} 
            )
            
            # 解析 JSON (清洗 markdown 標記)
            clean_text = response.text.replace("```json", "").replace("```", "").strip()
            parsed_data = json.loads(clean_text)
            
            # 成功了！直接回傳資料
            return parsed_data
            
        except Exception as e:
            error_msg = str(e)
            # 偵測是否為 429 (流量限制) 錯誤
            if "429" in error_msg:
                wait_time = base_wait_time * (attempt + 1) # 隨著次數增加等待時間 (20s, 40s...)
                print(f"⏳ (parse) 觸發流量限制，正在休息 {wait_time} 秒後重試... (第 {attempt+1} 次)")
                time.sleep(wait_time) # <--- 關鍵在這裡！讓程式睡覺
            else:
                # 如果是其他錯誤 (如 JSON 格式錯)，印出來並回傳 None，不要卡住
                print(f"⚠️ LLM 解析發生非流量錯誤: {e}")
                return None
    
    # 如果迴圈跑完 5 次還是失敗
    print(f"❌ 放棄此筆資料 (重試 {max_retries} 次仍失敗)")
    return None
# ==========================================
# 3. 產生 Embedding (含自動重試機制)
# ==========================================
def get_embedding(text):
    if not text or len(text) < 5: return None
    
    max_retries = 5
    base_wait_time = 10 

    for attempt in range(max_retries):
        try:
            # 主動先睡 1 秒，避免連續請求太快
            time.sleep(1) 
            
            result = genai.embed_content(
                model="models/gemini-embedding-001",
                content=text,
                task_type="retrieval_document"
            )
            return result['embedding']
            
        except Exception as e:
            if "429" in str(e):
                wait_time = base_wait_time * (attempt + 1)
                print(f"⏳ (embed) 流量限制，休息 {wait_time} 秒... (第 {attempt+1} 次)")
                time.sleep(wait_time)
            else:
                print(f"⚠️ Embedding 失敗: {e}")
                return None
    return None
def enrich_text(original_text, row, parsed):
    """
    將 爭議類型、疾病、治療 等 metadata 拼貼到原始文字前，
    增加向量搜尋的召回率 (Recall)。
    """
    if not original_text: return None
    
    # 1. 取出 metadata
    dispute_type = str(row['爭議類型']) if pd.notna(row['爭議類型']) else "一般爭議"
    # parsed.get 可能回傳 None，做個防呆
    d_list = parsed.get('diseases', []) or []
    t_list = parsed.get('treatments', []) or []
    
    diseases = ", ".join(d_list)
    treatments = ", ".join(t_list)
    
    # 2. 組合拼貼
    enriched = f"背景資訊 [爭議類型: {dispute_type} | 相關疾病: {diseases} | 相關治療: {treatments}]。 內容: {original_text}"
    
    return enriched
# ==========================================
# 4. 寫入 Neo4j (精細化節點 + 上下文拼貼版)
# ==========================================
def import_detailed_case(tx, row, parsed):
    case_id = row['評議字號']
    
    # --- A. 建立 Case 中心節點 (維持不變) ---
    tx.run("""
    MERGE (c:Case {id: $id})
    SET c.date = $date, 
        c.link = $link, 
        c.main_text = $outcome_text,
        c.full_summary = $summary
    """, id=case_id, date=row['時間'], link=row['連結'], 
         outcome_text=parsed.get('outcome_raw', ''), summary=row['摘要'])

    # --- B. 建立 Argument 節點 (加入拼貼 + Embedding) ---
    if parsed.get('argument_text'):
        # 1. 拼貼上下文 (為了搜尋準確)
        rich_text = enrich_text(parsed['argument_text'], row, parsed)
        # 2. 算向量
        arg_vec = get_embedding(rich_text)
        
        # 3. 寫入 (注意：text 存原始文字，embedding 存拼貼後的向量)
        query_arg = """
        MATCH (c:Case {id: $id})
        MERGE (a:Argument {id: $id + '_ARG'})
        SET a.text = $text
        MERGE (c)-[:HAS_ARGUMENT]->(a)
        WITH a
        CALL db.create.setNodeVectorProperty(a, 'embedding', $vector)
        """
        
        if arg_vec:
            tx.run(query_arg, id=case_id, text=parsed['argument_text'], vector=arg_vec)
        else:
            # 沒向量就只存文字 (移除 CALL 那行)
            tx.run(query_arg.split("WITH a")[0], id=case_id, text=parsed['argument_text'])

    # --- C. 建立 Issue 節點 (加入拼貼 + Embedding) ---
    if parsed.get('issue_text'):
        # 1. 拼貼
        rich_text = enrich_text(parsed['issue_text'], row, parsed)
        # 2. 算向量
        issue_vec = get_embedding(rich_text)
        
        # 3. 寫入
        query_issue = """
        MATCH (c:Case {id: $id})
        MERGE (i:Issue {id: $id + '_ISSUE'})
        SET i.text = $text
        MERGE (c)-[:HAS_ISSUE]->(i)
        WITH i
        CALL db.create.setNodeVectorProperty(i, 'embedding', $vector)
        """
        if issue_vec:
            tx.run(query_issue, id=case_id, text=parsed['issue_text'], vector=issue_vec)
        else:
            tx.run(query_issue.split("WITH i")[0], id=case_id, text=parsed['issue_text'])

    # --- D. 建立 Reasoning 節點 (加入拼貼 + Embedding) ---
    if parsed.get('reasoning_text'):
        # 1. 拼貼
        rich_text = enrich_text(parsed['reasoning_text'], row, parsed)
        # 2. 算向量
        reason_vec = get_embedding(rich_text)
        # 3. 寫入
        query_reason = """
        MATCH (c:Case {id: $id})
        MERGE (r:Reasoning {id: $id + '_REASON'})
        SET r.text = $text
        MERGE (c)-[:BASED_ON]->(r)
        WITH r
        CALL db.create.setNodeVectorProperty(r, 'embedding', $vector)
        """
        if reason_vec:
            tx.run(query_reason, id=case_id, text=parsed['reasoning_text'], vector=reason_vec)
        else:
            tx.run(query_reason.split("WITH r")[0], id=case_id, text=parsed['reasoning_text'])

    # --- E. 建立實體關係 (維持不變) ---
    if pd.notna(row['爭議類型']):
        tx.run("MATCH (c:Case {id: $id}) MERGE (t:DisputeType {name: $type}) MERGE (c)-[:IS_TYPE]->(t)", 
               id=case_id, type=row['爭議類型'])
    
    # 這裡加上 get 防止 None 錯誤
    for d in parsed.get('diseases', []) or []:
        tx.run("MATCH (c:Case {id: $id}) MERGE (n:MedicalCondition {name: $name}) MERGE (c)-[:INVOLVES_DISEASE]->(n)", 
               id=case_id, name=d)

    for t in parsed.get('treatments', []) or []:
        tx.run("MATCH (c:Case {id: $id}) MERGE (n:Treatment {name: $name}) MERGE (c)-[:INVOLVES_TREATMENT]->(n)", 
               id=case_id, name=t)
               
    for l in parsed.get('laws', []) or []:
        tx.run("MATCH (c:Case {id: $id}) MERGE (n:Law {name: $name}) MERGE (c)-[:CITES_LAW]->(n)", 
               id=case_id, name=l)
# ==========================================
# 5. 主程式
# ==========================================
try:
    df = pd.read_csv(CSV_FILE, encoding='utf-8-sig') 
except:
    try:
        df = pd.read_csv(CSV_FILE, encoding='cp950')
    except:
        print("❌ 讀取 CSV 失敗")
        exit()

print(f"📂 讀取 {len(df)} 筆資料，準備使用 LLM 進行精細化匯入...")

with GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver:
    
    # 1. 清空舊資料
    with driver.session() as session:
        user_input = input("⚠️ 這會清空資料庫並建立新結構！確定嗎？(y/n): ")
        if user_input.lower() == 'y':
            session.run("MATCH (n) DETACH DELETE n")
            session.run("DROP INDEX issue_embedding_index IF EXISTS")
            session.run("DROP INDEX reason_embedding_index IF EXISTS")
            
            print("建立 Issue 向量索引...")
            session.run("""
                CREATE VECTOR INDEX issue_embedding_index IF NOT EXISTS
                FOR (i:Issue) ON (i.embedding)
                OPTIONS {indexConfig: {`vector.dimensions`: 3072, `vector.similarity_function`: 'cosine'}}
            """)
            print("建立 Reasoning 向量索引...")
            session.run("""
                CREATE VECTOR INDEX reason_embedding_index IF NOT EXISTS
                FOR (r:Reasoning) ON (r.embedding)
                OPTIONS {indexConfig: {`vector.dimensions`: 3072, `vector.similarity_function`: 'cosine'}}
            """)
            print("建立 Argument 向量索引...")
            session.run("""
                CREATE VECTOR INDEX argument_embedding_index IF NOT EXISTS
                FOR (a:Argument) ON (a.embedding)
                OPTIONS {indexConfig: {`vector.dimensions`: 3072, `vector.similarity_function`: 'cosine'}}
            """)
        else:
            exit()

    # 2. 匯入資料迴圈
    with driver.session() as session:
        for index, row in df.iterrows():
            print(f"[{index+1}/{len(df)}] 處理: {row['評議字號']} (LLM 分析 + Embedding...)")
            
            # --- 🛠️ 補回：清洗連結邏輯 ---
            raw_link = str(row['連結'])
            if "https://ods.foi.org.tw/https://ods.foi.org.tw/" in raw_link:
                row['連結'] = raw_link.replace("https://ods.foi.org.tw/https://ods.foi.org.tw/", "https://ods.foi.org.tw/")
            # ---------------------------

            # LLM 解析
            summary_str = str(row['摘要'])
            parsed = parse_with_llm(summary_str)
            
            # ⚠️ 關鍵檢查：如果 parsed 是 None (LLM 失敗)，則跳過這一筆，避免當機
            if parsed:
                # 寫入
                session.execute_write(import_detailed_case, row, parsed)
            else:
                print(f"❌ 跳過: {row['評議字號']} (LLM 解析失敗)")

print("🎉 精細化知識圖譜匯入完成！")