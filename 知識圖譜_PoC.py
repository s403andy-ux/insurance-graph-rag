# -*- coding: utf-8 -*-
"""
Created on Fri Nov 28 15:51:02 2025

@author: s403a
"""

import streamlit as st
import google.generativeai as genai
from neo4j import GraphDatabase

# ==========================================
# 1. 設定區 (請填入你的真實資訊)
# ==========================================
# Neo4j 設定
NEO4J_URI = "neo4j+s://852dd995.databases.neo4j.io"
NEO4J_AUTH = ("neo4j", "z7IVVeG7ZJ2vjrhNlfGanxV2PySX6b5uTupiOvYTkUs")

# Gemini 設定 (Google AI Studio)
GEMINI_API_KEY = "AIzaSyB9j262nnV0-6iV_gWlXGG1ndf5tJhCcho"

# ==========================================
# 2. 初始化連線
# ==========================================
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('models/gemini-2.5-pro') # 使用 Flash 模型速度較快

# 連接 Neo4j
def run_cypher(query):
    with GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver:
        with driver.session() as session:
            result = session.run(query)
            return [record.data() for record in result]

# ==========================================
# 3. 核心 AI 邏輯 (Prompt Engineering)
# ==========================================
def get_answer_from_graph(user_question):
    # A. 定義 Schema (告訴 AI 你的圖譜長怎樣)
    schema_info = """
    你是 Neo4j Cypher 語法專家。請根據以下 Schema 將使用者的自然語言問題轉換為 Cypher 查詢語法。
    
    【節點 Nodes】
    - (:Case {id: '評議字號', date: '時間', link: '連結', full_summary: '摘要'})
    - (:DisputeType {name: '爭議類型'})
    - (:MedicalCondition {name: '疾病名稱'})
    - (:Treatment {name: '手術或處置名稱'})
    - (:Law {name: '法規名稱'})
    - (:Outcome {result: '判定結果'})
    
    【關係 Relationships】
    - (:Case)-[:IS_TYPE]->(:DisputeType)
    - (:Case)-[:INVOLVES_DISEASE]->(:MedicalCondition)
    - (:Case)-[:INVOLVES_TREATMENT]->(:Treatment)
    - (:Case)-[:CITES_LAW]->(:Law)
    - (:Case)-[:HAS_RESULT]->(:Outcome)
    
    【規則】
    1. 只能回傳 Cypher 語法，不要有 markdown 標記 (如 ```cypher)，不要有解釋。
    2. 使用 CONTAINS 進行模糊搜尋。
    3. 限制回傳最多 10 筆。
    4. 回傳 Case 的 id, full_summary 和 Outcome 的 result。
    """
    
    # B. 第一階段：讓 Gemini 寫 SQL (Cypher)
    prompt_to_cypher = f"{schema_info}\n\n使用者問題：{user_question}\nCypher查詢："
    response_cypher = model.generate_content(prompt_to_cypher)
    cypher_query = response_cypher.text.strip().replace("```cypher", "").replace("```", "")
    
    st.sidebar.markdown("### 🤖 AI 生成的查詢語法")
    st.sidebar.code(cypher_query, language="cypher")
    
    # C. 第二階段：去資料庫查資料
    try:
        db_results = run_cypher(cypher_query)
    except Exception as e:
        return f"查詢語法錯誤：{e}", cypher_query
    
    if not db_results:
        return "資料庫中找不到相關案例。", cypher_query

    # D. 第三階段：讓 Gemini 根據資料回答問題 (RAG)
    context = str(db_results)
    prompt_to_answer = f"""
    你是一個保險理賠專家。請根據以下從資料庫查到的案例資料，回答使用者的問題。
    如果資料中沒有答案，就說不知道，不要瞎掰。
    
    【案例資料】：
    {context}
    
    【使用者問題】：
    {user_question}
    
    【你的回答】：
    """
    final_response = model.generate_content(prompt_to_answer)
    return final_response.text, cypher_query

# ==========================================
# 4. 網頁介面 (Streamlit)
# ==========================================
st.set_page_config(page_title="保險評議知識圖譜 AI", page_icon="⚖️")
st.title("⚖️ 保險評議 AI 助手")
st.markdown("我是你的理賠爭議分析師。")

# 聊天介面
if "messages" not in st.session_state:
    st.session_state.messages = []

# 顯示歷史訊息
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# 輸入框
if prompt := st.chat_input("請問我想查詢什麼？"):
    # 顯示使用者問題
    st.chat_message("user").markdown(prompt)
    st.session_state.messages.append({"role": "user", "content": prompt})
    
    # 顯示 AI 正在思考
    with st.spinner("AI 正在分析圖譜資料中..."):
        answer, _ = get_answer_from_graph(prompt)
    
    # 顯示 AI 回答
    with st.chat_message("assistant"):
        st.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})

    