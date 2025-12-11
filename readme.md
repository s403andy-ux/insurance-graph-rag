# ⚖️ 保險評議 AI 助手 (Insurance GraphRAG)

## 📌 專案概述
本專案是一個基於圖形資料庫 (Graph Database) 與檢索增強生成 (RAG) 的智慧問答系統。
專為保險理賠申訴場景設計，協助使用者快速檢索過往評議案例、爭點與判決理由。

- **版本**: v1.0 (Vector-Only Multi-Index)
- **最後更新**: 2025-12-05

## 🛠️ 核心技術堆疊
- **Database**: Neo4j (Graph Database) - 儲存結構化圖譜與向量索引。
- **LLM / Embedding**: Google Gemini (gemini-2.5-flash) / models/text-embedding-004。
- **Interface**: Streamlit - 前端互動介面。
- **Language**: Python 3.9+

---

## 🏗️ 系統架構說明

### 1. 資料處理 (ETL) - `import_new_data.py`
系統的「地基」，負責將非結構化 CSV 資料轉為結構化圖譜。

*   **資料源**: `new_data.csv` (含評議字號、摘要、連結等)。
*   **結構化解析 (Structure Parsing)**:
    *   **方法**: 使用 LLM (`gemini-2.5-flash`) 取代傳統 Regex。
    *   **提取內容**: 自動將長篇摘要拆解為 `Issue` (爭點)、`Reasoning` (理由)、`Argument` (主張)，以及實體 (`MedicalCondition`, `Treatment`, `Law`)。
*   **向量化策略 (Vectorization Strategy)**:
    *   **模型**: `models/text-embedding-004` (維度 768)。
    *   **關鍵優化 - 上下文拼貼 (Context Enrichment)**: 在生成向量前，系統會自動將 `[爭議類型 | 疾病 | 治療]` 拼貼到 `Issue`、`Reasoning` 和 `Argument` 的原始文字前，大幅增加搜尋召回率。
*   **資料庫架構 (Schema)**:
    *   **中心節點**: `Case`
    *   **衛星節點 (具備 Vector)**: `Issue`, `Reasoning`, `Argument`
    *   **實體節點**: `MedicalCondition`, `Treatment`, `DisputeType`

### 2. 查詢與生成 (App) - `front.py`
系統的「大腦」，負責檢索與回答。

*   **檢索策略 (Retrieval Strategy)**: **多路徑向量搜尋 (Multi-Path Vector Search)**
    *   同時查詢三個獨立的向量索引：
        1.  `issue_embedding_index` (搜爭點)
        2.  `reason_embedding_index` (搜理由)
        3.  `argument_embedding_index` (搜申請人主張)
    *   **參數設定**: `TOP_K = 10` (每個索引取前 10 名)。
    *   **排序邏輯**: 將 30 筆候選資料混合，依相似度分數 (score) 排序，最終取前 10 名。
*   **生成策略 (Generation / RAG)**:
    *   **模型**: `gemini-2.5-flash`。
    *   **Prompt Engineering 重點**:
        1.  強制使用 Markdown 格式處理超連結（解決連結括號問題）。
        2.  禁止使用內部編號（如「案例 1」），強制使用「評議字號」。
        3.  要求 AI 綜合多個片段進行論述。

---

## 🚀 如何執行

### 前置準備
請確保 `.streamlit/secrets.toml` 已設定好 API Key。

### 1. 資料匯入 (僅需執行一次或資料更新時)
```bash
python import_new_data.py