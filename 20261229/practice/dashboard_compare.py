from pathlib import Path
from datetime import datetime
import json
import pandas as pd
import altair as alt
import streamlit as st

ROOT = Path(__file__).resolve().parent / "vllm-result"
STEPS = [1,4,8,16,32,64,128]
st.set_page_config(page_title="RNGD 벤치마크",layout="wide")

def monitor(path, date, duration):
    files = list(path.parent.glob("npu-*.csv"))
    if not files:
        return None
    try:
        end = datetime.strptime(date,"%Y%m%d-%H%M%S")
        def gap(f):
            return abs((end-datetime.fromisoformat(f.stem[4:])).total_seconds()-duration)
        best = min(files,key=gap)
        return best if gap(best)<max(5,duration*.2) else None
    except (ValueError,TypeError):
        return files[0] if len(files)==1 and len(list(path.parent.glob("*.json")))==1 else None

@st.cache_data(show_spinner=False,max_entries=256)
def sensors(file, stamp):
    t=pd.read_csv(file)
    for col in ["temperature","power_consumption"]:
        t[col]=pd.to_numeric(t[col],errors="coerce")
    return t.temperature.max(), t.groupby("timestamp").power_consumption.sum(min_count=1).mean()

def read():
    rows=[]
    errors=[]
    for f in sorted(ROOT.rglob("*.json")):
        try:
            i,o,c=map(int,f.parent.name.split("."))
            d=json.loads(f.read_text(encoding="utf-8-sig"))
            if not isinstance(d,dict) or "output_throughput" not in d:
                continue
            date=str(d.get("date",""))
            duration=float(d.get("duration") or 0)
            csv=monitor(f,date,duration)
            temp=watts=None
            if csv:
                try:
                    temp,watts=sensors(str(csv),csv.stat().st_mtime_ns)
                except (ValueError,KeyError,OSError,pd.errors.ParserError):
                    errors.append(csv.name)
            power=float(d.get("mean_power_consumption") or 0)
            if not power>0:
                power=watts if watts and watts>0 else None
            speed=float(d["output_throughput"])
            model=str(d.get("model_id") or "모델 미상")
            label=model+" · "+f.parent.parent.name.removeprefix("results-")
            row=dict(run=label,tokens=f"{i} / {o}",c=c,done=int(d["completed"]),
                     total=int(d["num_prompts"]),speed=speed,power=power,temp=temp,
                     efficiency=speed/power if power else None,date=date,file=f.name,
                     requests=d.get("request_throughput"))
            for stat in ["mean","median","p90","p95","p99"]:
                for field in ["ttft","tpot","itl","e2el"]:
                    val=d.get(f"{stat}_{field}_ms")
                    row[stat+"_"+field]=float(val)/(1000 if field=="e2el" else 1) if val is not None else None
            rows.append(row)
        except (ValueError,KeyError,TypeError,OSError,OverflowError):
            errors.append(f.name)
    return pd.DataFrame(rows),errors

st.caption("FURIOSA   /   RNGD     ·     vLLM SERVING")
st.title("vLLM 벤치마크 대시보드")
st.button("결과 다시 읽기")
df,errors=read()
saved = ROOT.parent.parent / "results" / "rngd_results.csv"
if saved.is_file() and (df.empty or st.radio("데이터 선택", ["저장한 CSV", "최신 JSON"], horizontal=True) == "저장한 CSV"):
    st.info("2026.12.29에 저장한 CSV를 표시합니다.")
    df = pd.read_csv(saved, encoding="utf-8-sig", dtype={"date": str})
if errors:
    st.warning(f"해석하지 못한 파일 {len(errors)}개 · "+", ".join(errors[:3]))
if df.empty:
    st.info("벤치마크 결과 대기 중 · 첫 실험이 끝난 뒤 결과 다시 읽기를 누르세요.")
    st.code(str(ROOT / "results-*" / "1024.1024.1" / "*.json"))
    st.stop()
a,b=st.columns(2)
tokens=a.selectbox("입력 / 출력 토큰",df.tokens.unique())
stats={"평균":"mean","중앙값":"median","P90":"p90","P95":"p95","P99":"p99"}
stat=b.selectbox("지연 시간 통계",list(stats))
df=df[df.tokens==tokens].sort_values(["date","file"]).drop_duplicates(["run","c"],keep="last").sort_values("c")
options=sorted(df.run.unique())
chosen=st.multiselect("비교할 실험",options,default=options[:2])
if not chosen:
    st.info("실험을 한 개 이상 선택하세요.")
    st.stop()
df=df[df.run.isin(chosen)].copy()
for k in ["ttft","tpot","e2el","itl"]:
    df[k]=df[stats[stat]+"_"+k]
for run in chosen:
    g=df[df.run==run].set_index("c")
    good=g[(g.done==g.total)&(g.total>0)]
    st.subheader(run)
    missing=sorted(set(STEPS)-set(g.index))
    st.caption(f"요청 성공 {g.done.sum()} / {g.total.sum()}   ·   {len(g)}개 조건 측정   ·   "+("미측정 "+str(missing) if missing else "기본 7개 조건 완료"))
    if len(good)<len(g):
        st.warning("실패가 포함된 조건은 처리량·효율·지연 최적값에서 제외했습니다.")
    cards=[("최대 출력 처리량","speed","tok/s",0),("최고 에너지 효율","efficiency","tok/J",1),
           ("최저 TTFT","ttft","ms",1),("최저 TPOT","tpot","ms",2),("최고 온도","temp","°C",1)]
    for col,(name,key,unit,dec) in zip(st.columns(5),cards):
        series=pd.to_numeric((g if key=="temp" else good)[key],errors="coerce").dropna()
        with col.container(border=True):
            st.caption(name)
            if series.empty:
                st.write("미측정")
                continue
            idx=series.idxmin() if key in ["ttft","tpot"] else series.idxmax()
            st.markdown(f"### {series[idx]:,.{dec}f} {unit}")
            extra=f" · 1개 대비 {series[idx]/series[1]:.1f}배" if key=="speed" and series.get(1,0)>0 else ""
            st.caption(f"동시 요청 {idx}개"+extra)

def chart(col,key,title,unit):
    with col.container(border=True):
        st.markdown("**"+title+"**")
        st.caption(unit)
        values=df[["run","c",key]].dropna()
        if values.empty:
            st.info("해당 측정값 없음")
            return
        base=alt.Chart(values).encode(
            x=alt.X("c:O",sort=sorted(df.c.unique().tolist()),title="동시 요청 수",axis=alt.Axis(labelAngle=0)),
            y=alt.Y(key+":Q",title=None,scale=alt.Scale(zero=True,nice=True)),
            color=alt.Color("run:N",sort=chosen,scale=alt.Scale(domain=chosen,scheme="tableau10"),legend=None),
            tooltip=[alt.Tooltip("run:N",title="실험"),alt.Tooltip("c:O",title="동시 요청"),alt.Tooltip(key+":Q",title=title,format=",.2f")])
        plot=base.mark_line(point=True,strokeWidth=2.5)
        if len(chosen)==1:
            plot=plot+base.transform_filter(alt.datum.c==int(values.c.max())).mark_text(dy=-12,align="right").encode(text=alt.Text(key+":Q",format=",.1f"))
        st.altair_chart(plot.properties(height=215),use_container_width=True)

if len(chosen)>1:
    legend=alt.Chart(pd.DataFrame({"run":chosen})).mark_circle(size=100).encode(
        y=alt.Y("run:N",sort=chosen,title=None,axis=alt.Axis(labelLimit=700)),
        color=alt.Color("run:N",scale=alt.Scale(domain=chosen,scheme="tableau10"),legend=None))
    st.altair_chart(legend.properties(height=len(chosen)*25,width=20))
st.subheader("처리량과 효율")
for col,item in zip(st.columns(3),[("speed","출력 처리량","tok/s · 높을수록 좋음"),("efficiency","에너지 효율","tok/J · 출력 처리량 ÷ 평균 전력"),("power","평균 전력","W · 모니터링 대상 합산")]):
    chart(col,*item)
st.subheader("지연 시간 · "+stat)
for col,item in zip(st.columns(3),[("ttft","첫 토큰까지 · TTFT","ms"),("tpot","첫 토큰 이후 토큰당 시간 · TPOT","ms"),("e2el","전체 응답 시간 · E2EL","초")]):
    chart(col,*item)
st.subheader("추가 지표")
for col,item in zip(st.columns(3),[("temp","최고 온도","°C · NPU 로그 기준"),("itl","토큰 간 지연 · ITL","ms"),("requests","요청 처리량","req/s")]):
    chart(col,*item)
st.caption("같은 실험·토큰 길이·동시 요청 수는 최신 JSON을 사용합니다. 온도는 실행 시각에 맞는 npu-*.csv에서 읽습니다. 그래프에는 부분 성공도 포함됩니다.")
st.dataframe(df[["run","c","done","total","speed","efficiency","power","temp","ttft","tpot","e2el","date"]].reset_index(drop=True))
st.download_button("전체 통계 CSV 저장",df.drop(columns=["ttft","tpot","e2el","itl"]).to_csv(index=False).encode("utf-8-sig"),"rngd_results.csv","text/csv")
