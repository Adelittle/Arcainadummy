import os
import json
import google.generativeai as genai
from openai import OpenAI
from datetime import datetime

class AIEngine:
    def __init__(self, gemini_api_key, groq_api_key, personality_data, alert_callback=None):
        self.personality_data = personality_data
        self.persona_prompt = personality_data.get('persona', "")
        self.ai_prompts = personality_data.get('ai_prompts', {})
        self.system_responses = personality_data.get('system_responses', {})
        self.alert_callback = alert_callback
        self.history_file = 'chat.json'
        
        # Init Groq via OpenAI SDK
        self.groq_api_key = groq_api_key
        self.groq_client = OpenAI(
            api_key=groq_api_key,
            base_url="https://api.groq.com/openai/v1"
        ) if groq_api_key else None
        
        # Init Gemini
        genai.configure(api_key=gemini_api_key)
        self.gemini_model = genai.GenerativeModel('gemini-flash-latest')
        
        self.chat_history = self._load_history()

    def _load_history(self):
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _save_history(self):
        with open(self.history_file, 'w', encoding='utf-8') as f:
            json.dump(self.chat_history, f, indent=4)

    def forget_memory(self):
        self.chat_history = []
        self._save_history()

    def generate_response(self, user_message, context_data=None):
        try:
            history_str = ""
            for msg in self.chat_history[-10:]:
                history_str += f"{msg['role']}: {msg['text']}\n"
                
            prompt = f"{self.persona_prompt}\n\nRecent History:\n{history_str}\n\nContext Data: {context_data}\n\nUser: {user_message}\nArcaina:"
            
            response_text = ""
            if self.groq_client:
                try:
                    response_text = self._call_groq(prompt)
                except Exception as groq_e:
                    print(f"Groq API Error: {groq_e}. Falling back to Gemini.")
                    response_text = self._call_gemini(prompt)
            else:
                response_text = self._call_gemini(prompt)
            
            self.chat_history.append({"role": "User", "text": user_message})
            self.chat_history.append({"role": "Arcaina", "text": response_text})
            self._save_history()
            
            return response_text
        except Exception as e:
            error_str = str(e)
            print(f"AI Engine Error: {error_str}")
            if "429" in error_str or "Quota" in error_str or "rate limit" in error_str.lower():
                if self.alert_callback:
                    self.alert_callback(f"🔴 AI API ERROR: Quota/Rate Limit Exceeded.\nError Details: {error_str[:250]}")
                return self.system_responses.get("ai_error_quota", "API Quota Exceeded.")
            return self.system_responses.get("ai_error_generic", "AI System Error.")

    def _call_groq(self, prompt):
        completion = self.groq_client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=1024,
            top_p=1,
        )
        return completion.choices[0].message.content

    def _call_gemini(self, prompt):
        response = self.gemini_model.generate_content(prompt)
        return response.text

    def _generate_stateless(self, prompt):
        try:
            if self.groq_client:
                try:
                    return self._call_groq(prompt)
                except Exception:
                    return self._call_gemini(prompt)
            return self._call_gemini(prompt)
        except Exception as e:
            print(f"Stateless AI Error: {e}")
            return self.system_responses.get("ai_error_stateless", "Stateless AI Error.")

    def get_daily_quest(self, context_data=None):
        prompt_template = self.ai_prompts.get("daily_quest", "")
        prompt = f"{self.persona_prompt}\n\nContext Data: {context_data}\n\n{prompt_template}"
        return self._generate_stateless(prompt)

    def get_level_up_praise(self, level, context_data=None):
        prompt_template = self.system_responses.get("level_up_praise_fallback", "Puji saya naik ke level {level}")
        prompt = f"{self.persona_prompt}\n\nContext Data: {context_data}\n\n{prompt_template.format(level=level)}"
        return self._generate_stateless(prompt)
