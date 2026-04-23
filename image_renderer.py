import os
from html2image import Html2Image

class ImageRenderer:
    def __init__(self):
        self.hti = Html2Image()
        self.template_path = os.path.join(os.path.dirname(__file__), "status_template.html")

    def generate_status_image(self, stats, exp_per_level, output_path="status_output.png"):
        try:
            with open(self.template_path, "r", encoding="utf-8") as f:
                html_content = f.read()

            total_exp = stats.get('exp', 0)
            level = int(total_exp / exp_per_level)
            
            # Pengalaman level saat ini relatif terhadap bar
            base_exp_for_level = level * exp_per_level
            target_exp_for_next = (level + 1) * exp_per_level
            
            current_level_exp = total_exp - base_exp_for_level
            
            exp_percentage = min(100, int((current_level_exp / exp_per_level) * 100))

            html_content = html_content.replace("{{LEVEL}}", str(level))
            html_content = html_content.replace("{{STREAK}}", str(stats.get('streak', 0)))
            html_content = html_content.replace("{{TOTAL_LOGINS}}", str(stats.get('total_logins', 0)))
            html_content = html_content.replace("{{CURRENT_EXP}}", f"{current_level_exp:.1f}")
            html_content = html_content.replace("{{NEXT_LEVEL_EXP}}", f"{exp_per_level:.1f}")
            html_content = html_content.replace("{{EXP_PERCENTAGE}}", str(exp_percentage))

            self.hti.screenshot(html_str=html_content, save_as=output_path, size=(800, 600))
            return output_path
        except Exception as e:
            print(f"[ERROR] Generate Status Image: {e}")
            return None
