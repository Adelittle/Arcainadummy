import os
from datetime import datetime, timedelta
import pytz
from data_manager import DataManager
from ai_engine import AIEngine
from image_renderer import ImageRenderer

class ArcainaBot:
    def __init__(self, api_key, groq_api_key=None, backup_callback=None, debug_mode=False, alert_callback=None):
        self.db = DataManager(on_save_callback=backup_callback)
        self.image_renderer = ImageRenderer()
        self.generated_image_path = None
        self.debug_mode = debug_mode
        
        # Load Personality
        self.personality_data = self.db.load_personality() or {}
        self.persona = self.personality_data.get('persona', "")
        self.ai_prompts = self.personality_data.get('ai_prompts', {})
        self.system_responses = self.personality_data.get('system_responses', {})
        
        self.ai = AIEngine(api_key, groq_api_key, self.personality_data, alert_callback)
        self.total_days_to_100 = 183
        self.exp_per_level = self.total_days_to_100 / 100.0

    def get_current_time(self):
        tz_wib = pytz.timezone('Asia/Jakarta')
        now = datetime.now(tz_wib)
        if self.debug_mode:
            now = now.replace(hour=4, minute=15, second=0, microsecond=0)
        return now

    def process_message(self, message_text, has_image=False):
        stats = self.db.get_stats()
        now = self.get_current_time()
        
        # Periodic checks
        self._check_and_apply_penalties(now)
        
        # Special Date: August 17
        if now.month == 8 and now.day == 17:
            return self._handle_august_17()

        # Check for missed login scolding
        is_morning = 4 <= now.hour < 6
        today_str = now.strftime('%Y-%m-%d')
        last_login_str = stats["last_login"].split('T')[0] if stats["last_login"] else None
        missed_today = (not is_morning and now.hour >= 6 and today_str != last_login_str)

        # Check for command
        cmd = message_text.strip().lower()
        if cmd == "status open":
            self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
            prompt = self.ai_prompts.get("status_report", "Laporan status.")
            return self.ai.generate_response(prompt, context_data=stats)
        elif cmd == "arcaina rest":
            return self._set_rest_day()
        elif cmd == "arcaina forget":
            self.ai.forget_memory()
            return self.system_responses.get("reboot", "Sistem reset.")
        elif cmd == "arcaina quest":
            return self.ai.get_daily_quest(context_data=stats)
        elif cmd == "arcaina command":
            return self._get_commands()
        
        # Handle Photo Login (4 AM - 6 AM)
        if has_image:
            if is_morning:
                return self._handle_login(now)
            else:
                self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
                prompt_template = self.ai_prompts.get("late_login", "Terlambat login jam {time}")
                return self.ai.generate_response(prompt_template.format(time=now.strftime('%H:%M')), context_data=stats)
        
        # Default AI chat with scolding context if missed
        msg_context = stats.copy()
        msg_context["current_time_wib"] = now.strftime('%H:%M:%S')
        if missed_today:
            msg_context["arcaina_mood"] = "angry_disappointed"
            prompt_template = self.ai_prompts.get("missed_login_chat", "Belum login jam {time}")
            msg_context["reason"] = prompt_template.format(time=now.strftime('%H:%M'))
            self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
            
        response = self.ai.generate_response(message_text, context_data=msg_context)
        
        # Post-process response to replace any AI placeholders
        response = response.replace("{{current_time}}", now.strftime('%H:%M WIB'))
        return response

    def _handle_login(self, now):
        stats = self.db.get_stats().copy()
        stats["current_time_wib"] = now.strftime('%H:%M:%S')
        today_str = now.strftime('%Y-%m-%d')
        last_login_str = stats["last_login"].split('T')[0] if stats["last_login"] else None
        
        if today_str == last_login_str:
            self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
            prompt = self.ai_prompts.get("already_logged_in", "Sudah login.")
            ai_praise = self.ai.generate_response(prompt, context_data=stats)
            static_resp = self.system_responses.get("already_logged_in_static", "Master sudah login.")
            return f"{static_resp}\n\n{ai_praise}"

        # Award EXP
        new_exp = stats["exp"] + 1
        old_level = int(stats["exp"] / self.exp_per_level)
        new_level = int(new_exp / self.exp_per_level)
        
        stats["exp"] = new_exp
        stats["total_logins"] += 1
        stats["last_login"] = now.isoformat()
        stats["days_logged_this_week"] += 1
        
        # Streak logic
        if last_login_str:
            last_login_date = datetime.fromisoformat(stats["last_login"]).date()
            if now.date() == last_login_date + timedelta(days=1):
                stats["streak"] += 1
            else:
                stats["streak"] = 1
        else:
            stats["streak"] = 1
            
        log_msg = f"Master telah berhasil login pada {now.strftime('%H:%M:%S WIB')}."
        self.db.update_stats(message=log_msg, **stats)
        self.db.add_history("login", 1, {"time": now.strftime('%H:%M')}, message=None) # No double message

        # Check for Level 100
        if new_level >= 100:
            return self._handle_finale()

        # Generate the visual status image
        self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)

        if new_level > old_level:
            prompt_template = self.ai_prompts.get("level_up", "Naik level {level}")
            prompt = prompt_template.format(level=new_level, exp=f"{new_exp:.1f}")
            return self.ai.generate_response(prompt, context_data=stats)
        else:
            prompt_template = self.ai_prompts.get("daily_login_success", "Login sukses jam {time}")
            prompt = prompt_template.format(time=now.strftime('%H:%M'), level=new_level, exp=f"{new_exp:.1f}")
            return self.ai.generate_response(prompt, context_data=stats)

    def _check_and_apply_penalties(self, now):
        stats = self.db.get_stats()
        # Ensure now is offset-aware for comparison
        tz_wib = pytz.timezone('Asia/Jakarta')
        week_start = datetime.strptime(stats["current_week_start"], '%Y-%m-%d').replace(tzinfo=tz_wib)
        
        # Determine the Monday of the current week
        current_monday = now - timedelta(days=now.weekday())
        
        # Check if we have entered a new calendar week
        if current_monday.date() > week_start.date():
            days_missed = 7 - stats["days_logged_this_week"]
            unexcused = max(0, days_missed - 1)
            
            penalty = unexcused * 2
            if penalty > 0:
                stats["exp"] = max(0, stats["exp"] - penalty)
                self.db.add_history("penalty", -penalty, {"missed_days": days_missed})
            
            # Reset week to current Monday
            stats["current_week_start"] = current_monday.strftime('%Y-%m-%d')
            stats["days_logged_this_week"] = 0
            stats["weekly_absences"] = 0
            stats["rest_day_active"] = False
            self.db.update_stats(message="Sistem melakukan reset mingguan kalender (Senin) dan sinkronisasi pinalti Master.", **stats)

    def _handle_august_17(self):
        stats = self.db.get_stats()
        prompt = self.ai_prompts.get("august_17", "17 Agustus.")
        return self.ai.generate_response(prompt, context_data=stats)

    def _handle_finale(self):
        stats = self.db.get_stats()
        prompt = self.ai_prompts.get("finale_level_100", "Level 100.")
        return self.ai.generate_response(prompt, context_data=stats)

    def check_missed_login_proactive(self, now):
        stats = self.db.get_stats()
        today_str = now.strftime('%Y-%m-%d')
        last_login_str = stats["last_login"].split('T')[0] if stats["last_login"] else None
        last_scold_date = stats.get("last_proactive_scold")
        
        # Scold if past 6 AM, hasn't logged in today, and hasn't scolded today
        if now.hour >= 6 and today_str != last_login_str and today_str != last_scold_date:
            # Check if today is a rest day
            if stats.get("rest_day_active") and stats.get("rest_day_date") == today_str:
                return None
            
            # Record scold
            stats["last_proactive_scold"] = today_str
            self.db.update_stats(message="Arcaina mengirim teguran pagi proaktif.", **stats)
            
            prompt_template = self.ai_prompts.get("proactive_morning_scold", "Belum login jam {time}")
            scold_prompt = prompt_template.format(time=now.strftime('%H:%M'))
            
            # Generate report image too for effect
            self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
            
            return self.ai.generate_response(scold_prompt, context_data=stats)
        return None

    def _get_status(self):
        stats = self.db.get_stats()
        level = int(stats["exp"] / self.exp_per_level)
        return (
            f"=== [ STATUS ARCAINA ] ===\n"
            f"Master: User\n"
            f"Level: {level}/100\n"
            f"Total EXP: {stats['exp']:.1f}/183.0\n"
            f"Streak: {stats['streak']} hari\n"
            f"Total Login: {stats['total_logins']}\n"
            f"Status Level: {'Meningkat' if stats['streak'] > 0 else 'Stagnan'}"
        )

    def _set_rest_day(self):
        stats = self.db.get_stats()
        if stats.get("weekly_absences", 0) >= 1:
            prompt = self.ai_prompts.get("rest_day_denied", "Libur habis.")
            return self.ai.generate_response(prompt, context_data=stats)
            
        stats["rest_day_active"] = True
        stats["rest_day_date"] = (now + timedelta(days=1)).strftime('%Y-%m-%d')
        stats["weekly_absences"] = stats.get("weekly_absences", 0) + 1
        self.db.update_stats(message=f"Master telah mengaktifkan jatah libur untuk tanggal {stats['rest_day_date']}.", **stats)
        self.generated_image_path = self.image_renderer.generate_status_image(stats, self.exp_per_level)
        prompt = self.ai_prompts.get("rest_day_confirmed", "Libur diklaim.")
        return self.ai.generate_response(prompt, context_data=stats)

    def _get_commands(self):
        now_str = self.get_current_time().strftime('%H:%M:%S WIB')
        header_template = self.system_responses.get("commands_header", "Commands:\n")
        list_str = self.system_responses.get("commands_list", "1. status open")
        return header_template.format(time=now_str) + list_str
