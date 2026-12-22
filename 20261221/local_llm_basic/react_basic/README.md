# react_basic — React 기초

> 메인 README로 돌아가기: [local_llm_basic](../README.md)

Vite로 만든 React 19 프로젝트로, 이후 로컬 LLM 채팅 앱의 프론트엔드를 위한 기초를 다룹니다.
이 폴더는 Python(uv)이 아니라 **Node.js(npm)** 로 패키지를 관리합니다.

## 설치 및 환경 셋팅

### 1단계. Node.js 설치

[nodejs.org](https://nodejs.org/)에서 **LTS 버전(22 이상 권장)** 을 받아 설치합니다. Vite 8은 오래된 Node.js 버전에서 실행되지 않습니다.
npm은 Node.js와 함께 설치됩니다.

```bash
node --version
npm --version
```

### 2단계. 패키지 설치

`package.json`에 적힌 React, Vite, ESLint를 `node_modules/`에 설치합니다. 처음 한 번만 하면 됩니다.

```bash
cd react_basic
npm install
```

### 3단계. 개발 서버 실행

```bash
npm run dev
```

- 브라우저에서 http://localhost:5173 에 접속합니다. 코드를 저장하면 화면이 바로 바뀝니다.
- 그 밖의 명령: `npm run lint`(코드 검사), `npm run build`(배포용 빌드 → `dist/`), `npm run preview`(빌드 결과 미리보기)

## 실습 컴포넌트

| 컴포넌트 | 학습 내용 |
|----------|-----------|
| `Header.jsx` | JSX 안에서 `{ }`로 변수 출력 ("로컬 LLM 채팅 앱") |
| `Greeting.jsx` | **props** 전달과 구조 분해 (`name`, `age`) |
| `Counter.jsx` | **useState**로 상태 관리, 버튼 `onClick` 이벤트 처리 |
| `App.jsx` | 여러 컴포넌트를 조합해 화면 구성 |
