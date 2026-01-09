import streamlit as st
import google.generativeai as genai
from neo4j import GraphDatabase

# ==========================================
# 1. 設定區 (請填入你的真實資訊)
# ==========================================
NEO4J_URI = st.secrets["NEO4J_URI"]
NEO4J_AUTH = ("neo4j", st.secrets["NEO4J_PASSWORD"])
GOOGLE_API_KEY = st.secrets["GOOGLE_API_KEY"]

# 設定模型 (請確認你的 API 支援的版本)
EMBEDDING_MODEL = "models/gemini-embedding-001"
CHAT_MODEL = "models/gemini-2.5-flash" # 或 "models/gemini-1.5-flash"

genai.configure(api_key=GOOGLE_API_KEY)
chat_model = genai.GenerativeModel(CHAT_MODEL)

# ==========================================
# 2. 核心功能：向量搜尋 (Vector Search)
# ==========================================
def get_embedding(text):
    try:
        result = genai.embed_content(
            model=EMBEDDING_MODEL,
            content=text,
            task_type="retrieval_query" # 查詢時要用 query 模式
        )
        return result['embedding']
    except Exception as e:
        st.error(f"Embedding 生成失敗: {e}")
        return None

def search_knowledge_graph(user_query):
    # 1. 把使用者的問題轉成向量
    vector = get_embedding(user_query)
    if not vector: return [], []

    results = []
    cypher_queries_log = [] # 用來顯示在側邊欄給你看

    with GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver:
        with driver.session() as session:
            
            # --- 路徑 A: 搜尋「爭點」 (Issue) ---
            # 找出最像的爭點，並回推是哪個 Case
            query_issue = """
            CALL db.index.vector.queryNodes('issue_embedding_index', 10, $vector)
            YIELD node AS issue, score
            MATCH (c:Case)-[:HAS_ISSUE]->(issue)
            RETURN c.id AS id, c.link AS link, c.main_text AS outcome, 
                   issue.text AS content, score, '本案爭點' AS type
            """
            result_issue = session.run(query_issue, vector=vector)
            data_issue = [r.data() for r in result_issue]
            results.extend(data_issue)
            cypher_queries_log.append("🔍 搜尋索引: issue_embedding_index (找爭點)")

            # --- 路徑 B: 搜尋「判斷理由」 (Reasoning) ---
            # 找出最像的理由，並回推是哪個 Case
            query_reason = """
            CALL db.index.vector.queryNodes('reason_embedding_index', 10, $vector)
            YIELD node AS reason, score
            MATCH (c:Case)-[:BASED_ON]->(reason)
            RETURN c.id AS id, c.link AS link, c.main_text AS outcome, 
                   reason.text AS content, score, '判斷理由' AS type
            """
            result_reason = session.run(query_reason, vector=vector)
            data_reason = [r.data() for r in result_reason]
            results.extend(data_reason)
            cypher_queries_log.append("🔍 搜尋索引: reason_embedding_index (找理由)")

            # --- 路徑 C: 搜尋「申請人主張」 (Argument) --- NEW!
            # 找出使用者的問題跟哪個申請人的抱怨最像
            query_arg = """
            CALL db.index.vector.queryNodes('argument_embedding_index', 10, $vector)
            YIELD node AS arg, score
            MATCH (c:Case)-[:HAS_ARGUMENT]->(arg)
            RETURN c.id AS id, c.link AS link, c.main_text AS outcome, 
                   arg.text AS content, score, '申請人主張' AS type
            """
            result_arg = session.run(query_arg, vector=vector)
            data_arg = [r.data() for r in result_arg]
            results.extend(data_arg)
            cypher_queries_log.append("🔍 搜尋索引: argument_embedding_index (找主張)")
    # 根據分數排序，取前 10 名最相關的片段
    results.sort(key=lambda x: x['score'], reverse=True)
    return results[:10], cypher_queries_log

# ==========================================
# 3. 核心功能：生成回答 (RAG) - 超連結優化版
# ==========================================
def generate_answer(user_query):
    # A. 去圖譜找資料
    retrieved_data, logs = search_knowledge_graph(user_query)
    
    # 如果沒找到資料
    if not retrieved_data:
        return "抱歉，我在知識圖譜中找不到相關的案例資訊。", logs, ""

    # B. 整理資料給 AI 看
    context_text = ""
    for idx, item in enumerate(retrieved_data):
        # 確保連結是字串，如果沒有連結就留空
        link_str = item['link'] if item['link'] else ""
        
        context_text += f"""
        === 資料片段 {idx+1} ===
        【評議字號】: {item['id']}
        【來源類型】: {item['type']}
        【判決主文】: {item['outcome']}
        【詳細內容】: {item['content']}
        【案例連結】: {link_str}
        ========================
        """

    # C. 組裝 Prompt (重點修改區)
    prompt = f"""
    你是一位專業的保險評議分析師。請根據以下檢索到的【資料片段】來回答使用者的問題。

    【嚴格回答格式規範】
    1. **超連結整合**：這是最重要的！請將連結直接整合在參考來源的文字中，使用 Markdown 格式：[參考來源：評議字號](該案例的連結)。
       - ✅ 正確範例：根據 [參考來源：113年評字第004968號](https://ods.foi.org.tw/...) 的判決...
       - ❌ 錯誤範例：參考來源：113年評字第004968號，連結：https://...
       - ❌ 錯誤範例：(案件連結：https://...)
    2. **如果沒有連結**：如果資料片段中【案例連結】是空的，則只顯示「參考來源：評議字號」純文字即可。
    3. **禁止裸露網址**：回答中**不要**再單獨列出網址，也不要用括號包住網址（這會導致連結失效）。
    4. **內容引用**：引用觀點時，請自然地將上述的超連結格式放入句尾或句中。
    5. **合併資訊**：如果多個片段來自同一評議字號，請整合成一段論述，不要重複列出。

    【資料片段】：
    {context_text}

    【使用者問題】：
    {user_query}
    """

    # D. 生成回答
    response = chat_model.generate_content(prompt)
    return response.text, logs, context_text

# ==========================================
# 4. 網頁介面 (Streamlit)
# ==========================================
st.set_page_config(page_title="進階評議知識圖譜", page_icon="⚖️", layout="wide")

st.title("⚖️ 保險評議 AI 專家 (RAG v2)")
st.caption("🚀 Powered by Neo4j Vector Search (Issue & Reasoning) + Gemini 2.5")

# 初始化對話紀錄
if "messages" not in st.session_state:
    st.session_state.messages = []

# 側邊欄：顯示 RAG 的黑盒子 (讓你看 AI 查到了什麼)
with st.sidebar:
    st.header("🕵️‍♂️ 檢索除錯區")
    st.info("這裡會顯示 AI 到底查到了哪些資料片段")
    debug_area = st.empty()

# 顯示歷史訊息
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# 處理使用者輸入
if prompt := st.chat_input("請輸入問題 (例如：關於手術認定有哪些爭點？)"):
    # 1. 顯示使用者問題
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # 2. AI 思考與檢索
    with st.chat_message("assistant"):
        with st.spinner("正在進行搜尋"):
            answer, logs, context = generate_answer(prompt)
            st.markdown(answer)
    
    # 3. 紀錄回答
    st.session_state.messages.append({"role": "assistant", "content": answer})

    # 4. 更新側邊欄資訊
    with debug_area.container():
        st.markdown("**執行紀錄:**")
        for log in logs:
            st.code(log, language="sql")
        
        st.markdown("**AI 參考的原始片段:**")
        st.text_area("Retrieved Context", context, height=400)