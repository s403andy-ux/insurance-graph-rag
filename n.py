# -*- coding: utf-8 -*-
"""
Created on Fri Nov 28 14:35:39 2025

@author: s403a
"""

import pandas as pd
import re
from neo4j import GraphDatabase

# ==========================================
# 1. 設定 Neo4j 連線
# ==========================================
URI = "neo4j+s://852dd995.databases.neo4j.io"  # 請換成你的 AuraDB URI
AUTH = ("neo4j", "z7IVVeG7ZJ2vjrhNlfGanxV2PySX6b5uTupiOvYTkUs")             # 請換成你的密碼

# ==========================================
# 2. 定義摘要解析器 (核心邏輯)
# ==========================================
def parse_summary(summary_text):
    """
    將摘要文字拆解成結構化資訊
    """
    info = {
        "disease": [],
        "treatment": [],
        "laws": [],
        "outcome": "Unknown"
    }
    
    # 移除多餘換行，統一格式
    if pd.isna(summary_text):
        return info
    
    # 1. 抓取判定結果 (第9點)
    # 邏輯：找 "9. 判定結果" 後面的文字
    outcome_match = re.search(r'9\.\s*判定結果[：:]\s*(.*?)(?=\n|$)', summary_text, re.DOTALL)
    if outcome_match:
        content = outcome_match.group(1)
        if "無理由" in content:
            info['outcome'] = "保險公司勝訴(拒賠有理)"
        elif "有理由" in content:
            info['outcome'] = "申請人勝訴(應理賠)"
        else:
            info['outcome'] = "部分理由或其他"

    # 2. 抓取法規 (第5點)
    law_match = re.search(r'5\.\s*引用法規[：:]\s*(.*?)(?=6\.)', summary_text, re.DOTALL)
    if law_match:
        content = law_match.group(1)
        # 簡單切分每一行或頓號
        lines = re.split(r'\n|、', content)
        for line in lines:
            clean_line = line.strip().replace('-', '').strip()
            if len(clean_line) > 3: # 過濾太短的雜訊
                info['laws'].append(clean_line)

    # 3. 抓取疾病與處理 (第3點) - 這是最難的，用簡單規則抓
    med_match = re.search(r'3\.\s*疾病與處理[：:]\s*(.*?)(?=4\.)', summary_text, re.DOTALL)
    if med_match:
        content = med_match.group(1)
        
        # 嘗試抓取 "疾病：" 或 "診斷為" 後面的字
        disease_pattern = re.search(r'(疾病|診斷)[：為](.*?)(?=\n|，|,|。|處理)', content)
        if disease_pattern:
            info['disease'].append(disease_pattern.group(2).strip())
        
        # 嘗試抓取 "處理：" 或 "接受" 後面的字
        treat_pattern = re.search(r'(處理方式|接受)(.*?)(?=\n|，|,|。)', content)
        if treat_pattern:
            # 這裡做一點清理，因為有時候會抓到 "於醫院接受..."
            raw_treat = treat_pattern.group(2).replace('所稱', '').replace('於醫院', '').strip()
            info['treatment'].append(raw_treat)

    return info

# ==========================================
# 3. Neo4j 寫入函式
# ==========================================
def import_case(tx, row_data, parsed_info):
    # 建立 Case 節點
    query_case = """
    MERGE (c:Case {id: $case_id})
    SET c.date = $date, 
        c.link = $link,
        c.full_summary = $summary
    """
    tx.run(query_case, case_id=row_data['評議字號'], date=row_data['時間'], 
           link=row_data['連結'], summary=row_data['摘要'])

    # 建立爭議類型關係
    if row_data['爭議類型']:
        query_type = """
        MATCH (c:Case {id: $case_id})
        MERGE (t:DisputeType {name: $type})
        MERGE (c)-[:IS_TYPE]->(t)
        """
        tx.run(query_type, case_id=row_data['評議字號'], type=row_data['爭議類型'])

    # 建立結果關係
    if parsed_info['outcome']:
        query_outcome = """
        MATCH (c:Case {id: $case_id})
        MERGE (o:Outcome {result: $result})
        MERGE (c)-[:HAS_RESULT]->(o)
        """
        tx.run(query_outcome, case_id=row_data['評議字號'], result=parsed_info['outcome'])

    # 建立疾病關係
    for disease in parsed_info['disease']:
        query_disease = """
        MATCH (c:Case {id: $case_id})
        MERGE (d:MedicalCondition {name: $name})
        MERGE (c)-[:INVOLVES_DISEASE]->(d)
        """
        tx.run(query_disease, case_id=row_data['評議字號'], name=disease)

    # 建立治療關係
    for treatment in parsed_info['treatment']:
        query_treat = """
        MATCH (c:Case {id: $case_id})
        MERGE (t:Treatment {name: $name})
        MERGE (c)-[:INVOLVES_TREATMENT]->(t)
        """
        tx.run(query_treat, case_id=row_data['評議字號'], name=treatment)

    # 建立法規關係
    for law in parsed_info['laws']:
        query_law = """
        MATCH (c:Case {id: $case_id})
        MERGE (l:Law {name: $name})
        MERGE (c)-[:CITES_LAW]->(l)
        """
        tx.run(query_law, case_id=row_data['評議字號'], name=law)

# ==========================================
# 4. 主執行程序
# ==========================================
# 讀取你的 CSV 檔案
df = pd.read_csv("pdf_cases_demand - 工作表1.csv") # 請修改檔名

# 連線並執行
with GraphDatabase.driver(URI, auth=AUTH) as driver:
    with driver.session() as session:
        for index, row in df.iterrows():
            print(f"正在處理案件: {row['評議字號']}...")
            
            # 解析摘要
            extracted_data = parse_summary(row['摘要'])
            
            # 寫入資料庫
            session.execute_write(import_case, row, extracted_data)

print("全部匯入完成！")

from neo4j import GraphDatabase

# 請填入你的資訊
URI = "neo4j+s://852dd995.databases.neo4j.io"
AUTH = ("neo4j", "z7IVVeG7ZJ2vjrhNlfGanxV2PySX6b5uTupiOvYTkUs")

def test_connection(tx):
    # 算一下裡面有多少個 Case 節點
    result = tx.run("MATCH (n:Case) RETURN count(n) AS count")
    return result.single()["count"]

try:
    with GraphDatabase.driver(URI, auth=AUTH) as driver:
        driver.verify_connectivity() # 先測連線
        print("✅ Python 連線成功！(資料庫是活著的)")
        
        with driver.session() as session:
            count = session.execute_read(test_connection)
            print(f"✅ 資料庫查詢成功！目前裡面有 {count} 筆案件資料。")
            
            if count == 0:
                print("⚠️ 警告：連線成功但資料庫是空的。可能是之前的匯入程式沒抓到資料。")

except Exception as e:
    print("❌ 連線失敗！原因如下：")
    print(e)