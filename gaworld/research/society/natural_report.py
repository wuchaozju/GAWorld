"""Self-contained Chinese reader for two audited natural-emergence conditions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from gaworld.research.society.natural import read
from gaworld.research.society.natural_audit import audit_seed


def dataset(source):
    protocol = read(source / "protocol.json")
    paired = read(source / "opt-in" / "protocol.json")
    if any(
        paired[k] != protocol[k] for k in ("seeds", "residents", "days", "organizations", "options", "model")
    ) or (
        paired["sha256"]["roster.json"] != protocol["sha256"]["roster.json"]
        or paired.get("arm") != "post_hoc_opt_in"
    ):
        raise ValueError("unmatched arms")
    for folder in (source, source / "opt-in"):
        if (
            hashlib.sha256((folder / "roster.json").read_bytes()).hexdigest()
            != protocol["sha256"]["roster.json"]
        ):
            raise ValueError("unmatched roster")
    data = {
        "model": protocol["model"]["name"],
        "people": [[p["id"], p["name"]] for p in read(source / "roster.json")],
        "seeds": protocol["seeds"],
        "days": protocol["days"],
        "runs": [],
    }
    for i, (folder, spec) in enumerate(((source, protocol), (source / "opt-in", paired))):
        for seed in spec["seeds"]:
            root = folder / str(seed)
            report, rows = audit_seed(root, spec)
            final = read(root / f"day-{spec['days'] + 1}.json")
            by_id = {c["command_id"]: c for c in final["commands"]}
            order_path = folder / "order.json"
            changes = {}
            if order_path.exists():
                for change in read(order_path)[str(seed)]["changed_receipts"]:
                    changes[change["day"], change["n"]] = change
            for row in rows:
                change = changes.pop((row["day"], row["agent_id"]), None)
                if change:
                    if change["before"] != row["status"] or change["action"] != row["action"]:
                        raise ValueError("mismatched order comparison")
                    row["reversed"] = change["reversed"]
                if row["command_id"]:
                    row["oid"] = by_id[row["command_id"]]["organization_id"]
                if i and row["day"] == 1:
                    name = f"0001-{row['agent_id']:04}.json"
                    before = read(source / str(seed) / "calls" / name)
                    after = read(root / "calls" / name)
                    if any(before[k] != after[k] for k in ("prompt", "seed", "menu")):
                        raise ValueError("unmatched first day")
            if changes:
                raise ValueError("unknown order comparison")
            cases = []
            for charter in final["charters"]:
                oid = charter["organization_id"]
                choices = [
                    r
                    for r in rows
                    if r.get("oid") == oid
                    and r["choice"] in ("found", "charter.join", "charter.withdraw", "charter.decline")
                ]
                cases.append(
                    {
                        "id": oid,
                        "goal": charter["goal"],
                        "governance": charter["governance"]["mode"],
                        "rule": charter["rule"],
                        "members": charter.get("founding_members", []),
                        "founder": charter["founder_id"],
                        "status": charter["status"],
                        "opened": charter["opened_day"],
                        "deadline": charter["deadline"],
                        "resolved": charter.get("resolved_day"),
                        "receipts": [r["command_id"] for r in choices],
                    }
                )
            data["runs"].append({"arm": i, "seed": seed, "report": report, "choices": rows, "cases": cases})
    return data


def render(source, out):
    encoded = json.dumps(dataset(source), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with out.open("x", encoding="utf-8") as handle:
        handle.write(PAGE.replace("__DATA__", encoded.replace("<", r"\u003c")))


PAGE = """<!doctype html>
<html lang="zh-Hans"><head><link rel="icon" href="data:,">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>谁会留下来？ · GAWorld 自然涌现实验</title>
<style>
*{box-sizing:border-box}
:root{--ink:#162f33;--line:#d5dfdc;--teal:#006d68;--muted:#506665;--bg:#f5f5ef}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
main{max-width:1060px;margin:auto;padding:30px 30px 62px}
header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;border-bottom:2px solid var(--ink);padding:0 0 14px;letter-spacing:.1em;font-size:13px;font-weight:700}
h1,h2,p{margin:0}h1{font:700 clamp(36px,6vw,64px)/1.27 "Songti SC",serif;margin:27px 0 10px;letter-spacing:-.04em}
h2{font-size:21px;line-height:1.5;margin:0 0 6px}
p{color:var(--muted)}.lead{max-width:53em;font-size:16px}
section{padding:23px 0;border-bottom:1px solid var(--line)}
.num{font:600 12px ui-monospace,monospace;color:var(--teal);margin-right:10px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{padding:9px 8px;text-align:right;border-bottom:1px solid var(--line)}
td:first-child,th:first-child{text-align:left;padding-left:0}
th{font-size:13px;color:var(--muted);font-weight:500}
td{font-weight:600}td:nth-child(3),td:last-child{color:var(--teal)}
small,.note{display:block;color:var(--muted);font-size:13px;margin-top:9px}
.line{display:flex;gap:15px;align-items:center;justify-content:space-between;flex-wrap:wrap}
button,select{font:inherit;cursor:pointer;color:var(--ink)}
select{background:#fff;border:1px solid #a7b8b5;border-radius:6px;padding:7px;max-width:100%}
.legend{margin:13px 0 10px;display:flex;flex-wrap:wrap;gap:6px 12px;font-size:13px}
.key{display:inline-flex;align-items:center;gap:5px}
.swatch{height:11px;width:11px;border-radius:2px}
.grid{display:grid;gap:4px;align-items:center;font-size:14px;min-width:440px}
.day{text-align:center;font:12px ui-monospace,monospace;color:var(--muted);padding-bottom:3px}
.cell{height:33px;border:0;border-radius:3px;position:relative;padding:0;font-weight:600}
.cell[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:1px}
.cell:focus-visible{outline:3px solid #cb6700;z-index:1}
.found{background:#066d69;color:white}.join{background:#acd9c7;color:#123e35}.withdraw{background:#ae452c;color:white}
.decline{background:#f1c497;color:#694321}.silent{background:#e1e6e2;color:#617372}.other{background:#465580;color:#fff}
.failed:after{content:"×";font-size:13px;position:absolute;right:3px;top:-2px}
.scroll{overflow:auto;padding:4px;margin:0 -4px}
.detail{margin-top:12px;border-left:4px solid var(--teal);background:white;padding:15px 18px}
.detail p{margin-top:4px}.code{font:12px/1.6 ui-monospace,monospace;overflow-wrap:anywhere;color:var(--muted);margin-top:7px}
#events{margin:14px 0 0;padding:0;list-style:none}
#events li{padding:7px 0;display:grid;grid-template-columns:86px 110px minmax(68px,1fr) minmax(72px,1fr) 96px;gap:4px;border-top:1px solid var(--line)}
#events li b{font-weight:600}.red{color:#a43d25}
#resolution{color:var(--teal);font-weight:600;margin-top:7px}footer{margin-top:22px;font-size:13px;color:var(--muted)}
@media(max-width:600px){main{padding:20px 15px 44px}body{font-size:14px}.lead{font-size:14px}td,th{font-size:12px;padding:7px 3px}
h2{font-size:19px}header{font-size:11px}.grid{font-size:12px;min-width:340px;gap:3px}
.cell{height:30px}.failed:after{font-size:11px;right:0;top:-2px}.detail{padding:11px}
#events li{font-size:12px;grid-template-columns:53px 60px 1fr 1fr 56px;gap:2px}}
</style></head>
<body><main>
<header><span>GAWORLD　/　人工社会实验</span><span id="meta"></span></header>
<h1>谁会留下来？</h1>
<p class="lead" id="lead"></p>
<section><h2><span class="num">01</span>从倡议到成立</h2>
<table><thead><tr><th>决策方式</th><th>倡议</th><th>加入登记</th><th>撤销</th><th>到期</th><th>招募中</th><th>成立</th></tr></thead><tbody id="summary"></tbody></table>
<p id="formed" style="margin-top:12px;font-weight:600;color:var(--teal)"></p><p class="note" id="comment"></p><p class="note" id="repeat"></p>
<p class="note">加入登记按受理次数计，同一倡议可有多人加入。撤销指发起人撤回，观察结束时仍在招募的倡议单列。先问意愿是观察首轮后追加的对照。同一模型及种子再次生成时，选择也可能变化。</p></section>
<section>
<div class="line"><h2><span class="num">02</span>每位居民每天做了什么</h2><select aria-label="实验条件和种子" id="run"></select></div>
<p>点选任一格，查看当天简报、提交动作和次日处理结果。</p>
<div class="legend" id="legend"></div>
<div class="scroll"><div id="matrix" class="grid"></div></div>
<div class="detail" id="detail" aria-live="polite"></div>
</section>
<section>
<div class="line"><h2><span class="num">03</span>一份倡议的全过程</h2><select aria-label="选择倡议" id="charter"></select></div>
<p>按受理顺序列出每次选择。当天决定次日处理，整批处理完毕后才核查三人门槛和发起人是否仍在。</p>
<ul id="events"></ul><p id="resolution"></p><p class="note" id="reversed"></p>
</section>
<footer id="foot"></footer>
</main>
<script>
const study=__DATA__;
const $=id=>document.getElementById(id);
const names=new Map(study.people), arms=['直接选动作','先问意愿'];
const tags={found:['创','发起倡议'],join:['加','请求加入'],withdraw:['撤','撤回签名'],decline:['拒','拒绝邀请'],silent:['·','不办理'],other:['其','组织事务']};
const labels={applied:'已受理',rejected:'已驳回',silent:'未提交',not_queued:'未入队'};
const stages={formed:'正式成立',cancelled:'发起人撤回',recruiting:'仍在招募',expired:'到期未成立'};
const tag=r=>r.choice.split('.').at(-1) in tags?r.choice.split('.').at(-1):'other';
const add=(root,t,text,cls='')=>{const e=document.createElement(t);e.textContent=text;e.className=cls;root.append(e);return e};
const sum=(xs,f)=>xs.reduce((a,b)=>a+f(b),0);
const perArm=study.days*study.people.length*study.seeds.length;
$('meta').textContent=study.model+'  /  '+study.people.length+' 人 × '+study.days+' 天 × '+study.seeds.length+' 个种子';
$('lead').textContent='从零个组织开始，每位居民每天可以提交一项事务，也可以照常生活。两组使用相同的居民和初始熟人关系。每组共 '+perArm+' 次居民决策。';
const stats=arms.map((label,i)=>{
 const xs=study.runs.filter(r=>r.arm===i), all=xs.flatMap(r=>r.choices);
 const n=s=>sum(xs,r=>r.report.charters[s]||0);
 const row=add($('summary'),'tr','');
 [label,sum(xs,r=>r.cases.length),all.filter(r=>r.choice==='charter.join'&&r.status==='applied').length,n('cancelled'),n('expired'),n('recruiting'),n('formed')].forEach(v=>add(row,'td',v));
 return all.filter(r=>r.status!=='silent').length;
});
$('comment').textContent='直接选择时，居民选了 '+stats[0]+' 次组织动作。先问意愿后，共选了 '+stats[1]+' 次。两组的提问和回答格式同时改变。';
const formed=study.runs.flatMap(r=>r.cases.filter(c=>c.status==='formed').map(c=>[r,c]));
$('formed').textContent=formed.length?formed.map(([r,c])=>arms[r.arm]+'组 · '+r.seed+' · 第 '+c.resolved+' 天，'+names.get(c.founder)+'发起的'+c.goal+'互助会由 '+c.members.length+' 人共同成立。').join(' '):'观察期内没有组织正式成立。';
const retest=study.runs.filter(r=>r.arm===1).flatMap(r=>r.choices.filter(x=>x.day===1&&x.consent).map(x=>[x,study.runs.find(y=>!y.arm&&y.seed===r.seed).choices.find(y=>y.day===1&&y.agent_id===x.agent_id)]));
if(retest.length)$('repeat').textContent='首日有 '+retest.length+' 次明确表达办理意愿。其中 '+retest.filter(([x,y])=>x.action!==y.action).length+' 次重新回答时，所选动作与直接选择组不同。';
for(const [k,v] of Object.entries(tags)){
 const span=add($('legend'),'span','','key');add(span,'i','','swatch '+k);add(span,'span',v[1]);
}
add($('legend'),'span','× 未受理');
study.runs.forEach((r,i)=>$('run').add(new Option(arms[r.arm]+' · '+r.seed,i)));
let current, selected;
function inspect(r,btn){
 if(selected)selected.setAttribute('aria-pressed','false');selected=btn;btn.setAttribute('aria-pressed','true');
 const d=$('detail');d.replaceChildren();
 const intent=r.consent===null?'':(r.consent?' · 有办理意愿':' · 无办理意愿');
 add(d,'strong',names.get(r.agent_id)+'　/　第 '+r.day+' 天'+intent+' · '+tags[tag(r)][1]);
 add(d,'p',r.brief);
 if(r.memory)add(d,'small','当日记忆　'+r.memory);
 const when=r.applied_day?'第 '+r.applied_day+' 天':'';
 const reason=r.reason==='charter is not recruiting'?'倡议已停止招募':r.reason;
 add(d,'div',when+' '+labels[r.status]+(reason?' · '+reason:''),r.status==='rejected'?'red':'');
 if(r.reversed)add(d,'small','固定当天所有人的选择，倒序提交后，该动作变为'+labels[r.reversed]+'。');
 if(r.action)add(d,'div',r.action,'code');
 if(r.oid&&current.cases.some(c=>c.id===r.oid)){$('charter').value=r.oid;trace()}
}
function trace(){
 const c=current.cases.find(x=>x.id===$('charter').value),list=$('events');list.replaceChildren();
 $('reversed').textContent='';
 if(!c){$('resolution').textContent='这轮没有登记倡议。';return}
 let signatures=0, peak=0, flipped=[];
 for(const id of c.receipts){
  const r=current.choices.find(v=>v.command_id===id), k=tag(r);
  if(r.status==='applied')signatures+=k==='found'||k==='join'?1:k==='withdraw'?-1:0;
  peak=Math.max(peak,signatures);
  if(r.reversed)flipped.push(names.get(r.agent_id)+'的'+tags[k][1]+'变为'+labels[r.reversed]);
  const li=add(list,'li','');
  add(li,'span','第'+r.applied_day+'天');add(li,'b',names.get(r.agent_id));add(li,'span',tags[k][1]);
  add(li,'span',labels[r.status],r.status==='rejected'?'red':'');add(li,'span',signatures+' 人签署');
 }
 if(flipped.length)$('reversed').textContent='倒序检查　'+flipped.join('，')+'。逐日单独倒转提交顺序，其他日期的经历和全部决策保持原样。';
 const formation=c.status==='formed'?'。创始成员为'+c.members.map(id=>names.get(id)).join('、')+'。章程采用'+(c.rule==='need_first'?'困难优先':'等额分配')+'，由'+(c.governance==='member_vote'?'成员表决':'负责人决定')+'。':'';
 const explanation=(peak>=3&&c.status==='cancelled')?'。处理中曾有 '+peak+' 人签署，整批结算时发起人已经退出。':'';
 $('resolution').textContent=c.goal+' · '+(c.resolved?'第 '+c.resolved+' 天'+(stages[c.status]||c.status):'观察结束时仍在招募，截止第 '+c.deadline+' 天')+formation+explanation;
}
function show(){
 current=study.runs[Number($('run').value)];
 const grid=$('matrix'), options=$('charter');grid.replaceChildren();options.replaceChildren();
 grid.style.gridTemplateColumns='minmax(46px,1.7fr) repeat('+study.days+',minmax(24px,1fr))';
 add(grid,'div','居民');for(let t=1;t<=study.days;t++)add(grid,'div','D'+t,'day');
 const sorted=[...current.cases].sort((a,b)=>Number(b.status==='formed')-Number(a.status==='formed')||b.receipts.length-a.receipts.length);
 sorted.forEach(c=>options.add(new Option(names.get(c.founder)+' · '+c.id,c.id)));options.disabled=!sorted.length;
 const focus=sorted[0]?.receipts.at(-1);
 let initial;
 study.people.forEach(([id,name])=>{
  add(grid,'div',name);
  current.choices.filter(r=>r.agent_id===id).forEach(r=>{
   const k=tag(r), btn=add(grid,'button',tags[k][0],'cell '+k+(['rejected','not_queued'].includes(r.status)?' failed':''));
   btn.title=name+' 第'+r.day+'天 '+tags[k][1]+' '+labels[r.status];btn.setAttribute('aria-label',btn.title);
   btn.setAttribute('aria-pressed','false');btn.onclick=()=>inspect(r,btn);
   if(!initial||r.command_id===focus)initial=btn;
  });
 });
 initial.click();trace();
 const eligible=k=>current.report.counts[k].offered_resident_days;
 $('foot').textContent='本轮可选机会按居民日计，提案 '+eligible('propose_rule')+'，表决 '+eligible('cast_vote')+'，组建议题联盟 '+eligible('organize')+'，公共空间行动 '+eligible('practice')+'，提出分立 '+eligible('offer.split')+'。没有选择机会时，不能据此判断居民的偏好。实验只反映当前模型、候选菜单与规则下的模拟行为。';
}
$('run').onchange=show;$('charter').onchange=trace;
$('run').value=String(formed.length?study.runs.indexOf(formed[0][0]):study.runs.reduce((best,r,i,arr)=>Math.max(0,...r.cases.map(c=>c.receipts.length))>Math.max(0,...arr[best].cases.map(c=>c.receipts.length))?i:best,0));
show();
</script></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    render(args.source, args.out)
