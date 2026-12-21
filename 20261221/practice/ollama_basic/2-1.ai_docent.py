# 실습 : image to text
from ollama import chat

IMAGE_PATH = "imgs/sunflower.jpg"
# MODEL_NAME = "gemma4:e2b"          # CPU·RAM 16GB에서 실행 가능 (4.6GB)
MODEL_NAME = "dlasher/Qwen3-VL-2B-Instruct:IQ4_NL"   # RAM 8GB용 가벼운 비전 모델 (1.9GB)
# MODEL_NAME = "qwen3.5:9b"

response = chat(
    model=MODEL_NAME,
    messages=[
        {
            "role": "user",
            "content": """
이 이미지를 한국어로 설명해줘.

다음 형식으로 답변해줘.
1. 전체 장면
2. 주요 객체
3. 배경
4. 이미지에서 추론 가능한 상황
""",
            "images": [IMAGE_PATH],
        }
    ],
    think=False,
    stream=False,
    
    # stream=True,
)

print(response.message.content)

# for chu"nk in response:
#     print(chunk.message.content, end="", flush=True)