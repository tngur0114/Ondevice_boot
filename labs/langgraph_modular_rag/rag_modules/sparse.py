"""한국어 BM25 토크나이저. 1-6차시 노트북에서 만든 코드다.

BM25를 공백으로 자르면 한국어 조사를 떼지 못한다("AI가", "AI를"이 다른 단어가 된다).
그래서 kiwipiepy로 형태소를 나눈 뒤 의미 있는 품사만 남긴다.
1-7차시부터는 LangChain BM25Retriever의 preprocess_func로 이 함수를 넘긴다.
"""

from kiwipiepy import Kiwi

# 남길 품사: 일반명사, 고유명사, 외국어, 한자, 숫자, 어근, 동사·형용사 어간
# 사용: 내부(tokenize_ko)
KEEP_TAGS = ["NNG", "NNP", "SL", "SH", "SN", "XR", "VV", "VA"]

# 형태소 분석기가 잘게 쪼개 버리는 도메인 용어. 사용자 사전에 등록한다.
# 사용: 내부(모듈 준비 코드)
USER_WORDS = ["소버린", "공간컴퓨팅", "월드모델", "이기종", "희소"]

kiwi = Kiwi()
for word in USER_WORDS:
    kiwi.add_user_word(word, "NNP")


# ------------------------------------------------------------
# 1-6차시: 한국어 토큰화
# ------------------------------------------------------------
def tokenize_ko(text):
    """형태소 분석 후 의미 있는 품사만 남긴다. 영문은 소문자로 맞춘다.
    사용: 파트1(1-7)
    """
    tokens = []
    for token in kiwi.tokenize(text):
        if token.tag not in KEEP_TAGS:
            continue
        if token.tag == "SL":
            tokens.append(token.form.lower())
        else:
            tokens.append(token.form)
    return tokens
