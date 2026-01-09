#  Insurance Dispute GraphRAG
### 保險評議案例 × 知識圖譜 × 向量搜尋 × RAG 問答系統

> This project demonstrates an end-to-end **GraphRAG pipeline** for insurance dispute analysis,  
> combining **LLM-based parsing, Neo4j graph database, vector search, and RAG QA**.

---

##  專案簡介（Project Overview）

本專案是一套 **以保險評議中心案例為核心的 GraphRAG（Graph-based Retrieval-Augmented Generation）系統**，  
結合 **LLM 結構化解析、Neo4j 圖形資料庫、向量搜尋（Vector Search）與 Streamlit 問答介面**，  
用於支援 **保險理賠爭議分析、案例比對與決策輔助**。

###  專案目標
- 將「非結構化的評議案例摘要」轉為 **可查詢、可推理、可向量化的知識圖譜**
- 支援自然語言提問，例如：
  - 「關於手術認定，有哪些常見爭點？」
  - 「哪些案例在疾病認定上被否決？」

---

##  系統特色（Key Features）

-  **LLM-based 精細結構化解析（非 Regex）**
-  **Multi-Index Vector Search（Issue / Reasoning / Argument）**
-  **Graph + Vector 混合檢索架構**
-  **Context Enrichment 提升向量召回率**
-  **RAG 生成回答並附上原始案例超連結**
-  **完整檢索除錯視窗（Cypher + Retrieved Context）**

---

##  技術堆疊（Tech Stack）

| Layer | Technology |
|------|-----------|
| LLM | Google Gemini 2.5 Flash |
| Embedding | Gemini Embedding (`models/gemini-embedding-001`) |
| Graph DB | Neo4j (Vector Index) |
| Backend | Python 3.9+ |
| Frontend | Streamlit |
| Retrieval | Neo4j Vector Search |
| Paradigm | GraphRAG |

---

##  系統架構（Architecture）

```text
CSV（評議案例）
   ↓
LLM 結構化解析
   ↓
Graph Schema（Case / Issue / Reasoning / Argument）
   ↓
Context Enriched Embedding
   ↓
Neo4j Vector Index（3 條檢索路徑）
   ↓
RAG 問答生成（Gemini）
"# insurance-graph-rag" 
