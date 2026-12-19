
from services.vision_ai import analyze_screenshot

print("Starting Gemini Vision AI test...")

try:
    result = analyze_screenshot(
        screenshot_path="screenshots/page_3.png",
        page_url="http://localhost:5173/sample/about"
    )

    print("\n========== GEMINI AI ANALYSIS ==========\n")
    print(result)
    print("\n========================================")

except Exception as error:
    print("\nVision AI test failed!")
    print(f"Error: {error}")
