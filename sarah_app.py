import streamlit as st
import requests
import json
import os
from gtts import gTTS
import io
import base64
from streamlit_mic_recorder import mic_recorder
import re

# --- 1. 設定與檔案路徑 ---
st.set_page_config(page_title="Sarah 3.2 Pro", layout="wide", page_icon="🤖")

# 定義持久化檔案
HISTORY_FILE = "sarah_history.json"
VOCAB_FILE = "sarah_vocab.json"

# API 設定
if "GEMINI_API_KEY" not in st.secrets:
    st.error("❌ 找不到 API KEY，請檢查 .streamlit/secrets.toml")
    st.stop()

API_KEY = st.secrets["GEMINI_API_KEY"]
MODEL_NAME = "gemini-2.5-pro" 
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={API_KEY}"

# --- 2. 資料處理邏輯 (具備自癒機制) ---
def load_data(file, default=[]):
    if os.path.exists(file):
        try:
            with open(file, "r", encoding="utf-8") as f:
                data = json.load(f)
                # 自癒邏輯：檢查單字庫格式是否為舊版的 int，若是則重置防止 TypeError
                if file == VOCAB_FILE and isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, int): return {} 
                return data
        except: return default
    return default

def save_data(file, data):
    with open(file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# 初始化 Session State
if "messages" not in st.session_state:
    st.session_state.messages = load_data(HISTORY_FILE)
if "vocab" not in st.session_state:
    st.session_state.vocab = load_data(VOCAB_FILE, default={})

# --- 3. 單字提取：自動分類 ---
def extract_vocab(text):
    """
    從 Sarah 的回覆中提取 **粗體** 內容並自動分類。
    3 個單字以上分類為 Sentences，以下為 Words。
    """
    items = re.findall(r'\*\*(.*?)\*\*', text)
    for item in items:
        if item not in st.session_state.vocab:
            category = "Sentences" if len(item.split()) > 3 else "Words"
            st.session_state.vocab[item] = {"count": 1, "type": category}
        else:
            # 確保舊資料不會導致增加次數時報錯
            if isinstance(st.session_state.vocab[item], dict):
                st.session_state.vocab[item]["count"] += 1
    save_data(VOCAB_FILE, st.session_state.vocab)

# --- 4. Sarah 大腦核心 ---
def call_sarah(current_input, is_audio=False):
    headers = {'Content-Type': 'application/json'}
    system_prompt = (
        "You are Sarah, a warm and professional English tutor with long-term memory. "
        "Your goals: \n"
        "1. Correct user's grammar naturally and bold the key phrases using **bold**. \n"
        "2. Reference past conversations to show you remember the user. \n"
        "3. Keep the conversation engaging and always end with a thoughtful question."
    )
    
    contents = []
    # 載入最近 10 條歷史紀錄作為上下文
    for m in st.session_state.messages[-10:]:
        role = "user" if m["role"] == "user" else "model"
        text = m["content"] if m["content"] != "*(Voice message sent)*" else "The user sent an audio message."
        contents.append({"role": role, "parts": [{"text": text}]})
    
    # 處理當前輸入（語音或文字）
    if is_audio:
        new_parts = [{"inline_data": {"mime_type": "audio/wav", "data": current_input}}]
    else:
        new_parts = [{"text": current_input}]
    
    contents.append({"role": "user", "parts": new_parts})
    payload = {"system_instruction": {"parts": [{"text": system_prompt}]}, "contents": contents}
    
    try:
        response = requests.post(API_URL, headers=headers, json=payload, timeout=30)
        res_json = response.json()
        res_text = res_json['candidates'][0]['content']['parts'][0]['text']
        
        # 成功獲取回覆後提取單字
        extract_vocab(res_text)
        return res_text
    except Exception as e:
        return f"⚡ Sarah 稍微斷線了，請檢查網絡或 API：{str(e)}"

# --- 5. UI 介面設計 ---
st.title("🤝 Sarah 3.2 Pro (Smart Edition)")

# 側邊欄：設定與單字庫
with st.sidebar:
    st.header("⚙️ 學習設定")
    speech_speed = st.slider("Sarah 說話速度", 0.7, 1.2, 1.0, 0.1)
    is_slow = True if speech_speed < 0.9 else False
    
    st.divider()
    st.header("📓 智慧單字庫")
    if st.session_state.vocab:
        for cat in ["Words", "Sentences"]:
            st.subheader(f"📍 {cat}")
            for item, info in st.session_state.vocab.items():
                if isinstance(info, dict) and info.get("type") == cat:
                    st.write(f"- {item} ({info['count']} 次)")
    else:
        st.write("目前還沒有紀錄單字喔！")
    
    st.divider()
    if st.button("🗑️ 重置所有紀錄"):
        st.session_state.messages = []
        st.session_state.vocab = {}
        if os.path.exists(HISTORY_FILE): os.remove(HISTORY_FILE)
        if os.path.exists(VOCAB_FILE): os.remove(VOCAB_FILE)
        st.rerun()

# 聊天歷史渲染
for i, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        # 語音輸出：僅針對最新的一條 Assistant 訊息
        if msg["role"] == "assistant" and i == len(st.session_state.messages) - 1:
            try:
                # 移除 Markdown 符號以優化 TTS 效果
                clean_text = re.sub(r'[*#_~`>]', '', msg["content"])
                tts = gTTS(text=clean_text, lang='en', slow=is_slow)
                fp = io.BytesIO()
                tts.write_to_fp(fp)
                st.audio(fp, format='audio/mp3', autoplay=False)
            except Exception:
                pass

# 輸入區控制
col1, col2 = st.columns([1, 4])
with col1:
    audio_data = mic_recorder(start_prompt="🎤 語音", stop_prompt="🛑 停止", just_once=True, key='mic')

with col2:
    user_text = st.chat_input("用英文跟 Sarah 聊聊吧...")

# 邏輯判斷：優先處理語音
active_input, is_audio, label = None, False, ""

if audio_data:
    active_input = base64.b64encode(audio_data['bytes']).decode('utf-8')
    is_audio, label = True, "*(Voice message sent)*"
elif user_text:
    active_input, is_audio, label = user_text, False, user_text

# 執行對話
if active_input:
    st.session_state.messages.append({"role": "user", "content": label})
    with st.spinner("Sarah 正在思考中..."):
        reply = call_sarah(active_input, is_audio)
    st.session_state.messages.append({"role": "assistant", "content": reply})
    save_data(HISTORY_FILE, st.session_state.messages)
    st.rerun()