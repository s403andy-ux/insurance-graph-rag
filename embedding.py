import google.generativeai as genai
import toml

# 讀取你的 API Key
secrets = toml.load(".streamlit/secrets.toml")
genai.configure(api_key=secrets["GOOGLE_API_KEY"])

print("🔍 你的 API Key 可以使用的 Embedding 模型列表：")
print("-" * 50)

for m in genai.list_models():
    # 篩選支援 'embedContent' (嵌入) 功能的模型
    if 'embedContent' in m.supported_generation_methods:
        print(f"名稱: {m.name}")
        print(f"描述: {m.description[:50]}...") # 只印前50字
        print("-" * 50)