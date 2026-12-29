"""Run beside script_run.sh: uv run streamlit run dashboard.py --server.port 8502"""
from pathlib import Path
import json
import math
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent / "vllm-result"
EXPECTED = [1, 4, 8, 16, 32, 64, 128]
FIELDS = {
    "output_throughput": "출력 처리량 (tok/s)",
    "request_throughput": "요청 처리량 (req/s)",
    "mean_ttft_ms": "평균 TTFT (ms)",
    "p99_ttft_ms": "P99 TTFT (ms)",
    "mean_tpot_ms": "평균 TPOT (ms)",
    "mean_itl_ms": "평균 ITL (ms)",
    "mean_e2el_ms": "평균 전체 지연 (ms)",
    "p99_e2el_ms": "P99 전체 지연 (ms)",
}


def load_results(root):
    rows, errors = [], []
    for path in sorted(root.glob("*/*/*.json")):
        try:
            inp, out, concurrency = map(int, path.parent.name.split("."))
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or "output_throughput" not in data:
                continue
            row = {"실험": path.parent.parent.name, "모델": str(data.get("model_id", "미상")),
                   "토큰 (입력 → 출력)": f"{inp} → {out}", "동시 요청": concurrency,
                   "완료": int(data["completed"]), "요청": int(data["num_prompts"]),
                   "시각": str(data.get("date", path.stem)), "파일": path.name}
            for key, name in FIELDS.items():
                value = data.get(key)
                row[name] = float(value) if value is not None and math.isfinite(float(value)) else None
            rows.append(row)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            errors.append(str(path.relative_to(root)))
    return pd.DataFrame(rows), errors


def main():
    st.set_page_config(page_title="RNGD 실험 기록", page_icon="📊", layout="wide")
    st.caption("FURIOSA  /  RNGD     •     vLLM SERVING BENCHMARK")
    st.title("동시 요청에 따른 추론 성능")
    st.button("결과 다시 읽기")
    df, errors = load_results(ROOT)
    if errors:
        with st.expander(f"읽지 못한 파일 {len(errors)}개"):
            st.text("\n".join(errors))
    if df.empty:
        st.info("아직 읽을 수 있는 벤치마크 결과가 없습니다. 결과가 저장되면 위 버튼을 누르세요.")
        st.code(str(ROOT / "results-이름_포트" / "1024.1024.1" / "*.json"))
        st.caption("모델 서버가 실행 중인지 확인한 뒤 실습 폴더에서 결과 파일을 확인하세요.")
        st.code("find vllm-result -name '*.json' | head", language="bash")
        return
    for col, key in zip(st.columns(3), ["실험", "모델", "토큰 (입력 → 출력)"]):
        choice = col.selectbox(key, sorted(df[key].unique()))
        df = df[df[key] == choice]
    df = df.sort_values(["동시 요청", "시각", "파일"])
    last = df.drop_duplicates("동시 요청", keep="last").set_index("동시 요청")
    st.caption("같은 조건을 여러 번 실행한 경우 그래프에는 동시 요청 수별 마지막 기록을 표시합니다.")
    missing = sorted(set(EXPECTED) - set(last.index))
    if missing:
        st.info("아직 결과가 없는 기본 동시 요청 수: " + ", ".join(map(str, missing)))
    if (last["완료"] != last["요청"]).any():
        st.warning("일부 요청이 완료되지 않았습니다. 최고 처리량은 모든 요청이 완료된 조건에서만 고릅니다.")
    valid = last[(last["완료"] == last["요청"]) & (last["완료"] > 0)]
    speed = valid[FIELDS["output_throughput"]].dropna()
    if not speed.empty:
        best = speed.idxmax()
        ttft = last.loc[best, FIELDS["mean_ttft_ms"]]
        cols = st.columns(3)
        cols[0].metric("최고 출력 처리량", f"{speed.max():,.2f} tok/s")
        cols[1].metric("이때 동시 요청 수", str(best))
        cols[2].metric("이때 평균 첫 토큰 지연", f"{ttft:,.1f} ms" if pd.notna(ttft) else "미측정")
    for col, title, keys in [
        (st, "출력 처리량 · tok/s", ["output_throughput"]),
        (st, "첫 토큰 지연 · ms", ["mean_ttft_ms", "p99_ttft_ms"]),
        (st, "출력 토큰당 지연 · ms", ["mean_tpot_ms"]),
    ]:
        values = last[[FIELDS[k] for k in keys]].dropna(axis=1, how="all")
        if not values.empty:
            col.subheader(title)
            if len(values) == 1:
                col.bar_chart(values)
            else:
                col.line_chart(values)
    st.caption("가로축은 동시 요청 수입니다. TTFT는 첫 토큰까지 걸린 시간, TPOT는 첫 토큰 이후 토큰당 생성 시간입니다. P99는 99번째 백분위수로 표본이 적으면 해석에 주의하세요.")
    st.subheader("실행별 상세 결과")
    st.dataframe(df.drop(columns=["실험", "모델", "토큰 (입력 → 출력)"]).reset_index(drop=True))
    st.download_button("선택한 실험 CSV 저장", df.to_csv(index=False).encode("utf-8-sig"),
                       "rngd_benchmark.csv", "text/csv")


if __name__ == "__main__":
    main()
