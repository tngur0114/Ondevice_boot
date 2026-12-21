# 실습 : image to text
import ollama

response = ollama.chat(
    # -instruct: 생각(thinking) 과정 없이 바로 답하는 버전. CPU에서 훨씬 빠름 (1.9GB)
    # 사양별 모델은 README의 "사양별 추천 모델" 참고 (예: qwen3-vl:4b-instruct, qwen3-vl:8b-instruct)
    model="qwen3-vl:2b-instruct",
    messages=[
        {
            "role": "user",
            "content": "이 이미지를 한국어로 설명해줘. 주요 객체, 배경, 상황을 구분해서 설명해줘.",
            "images": ["imgs/sunflower.jpg"]
        }
    ]
)

print(response["message"]["content"])