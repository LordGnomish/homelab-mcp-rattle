"""Full, explicitly expected fictional projection vectors; independent of native source."""
import json,subprocess,sys,copy
from pathlib import Path
ROOT=Path(__file__).parent
seed=json.loads((ROOT/"public-source-seed.json").read_text())
sitekeys="site_title evcc_version currency pv_power_w grid_power_w home_power_w autarky_home_ratio autarky_loadpoints_ratio green_share_home_pct green_share_loadpoints_pct battery smart_cost_type smart_cost_available tariff_grid tariff_feedin tariff_co2 loadpoints".split()
batkeys="configured soc_pct power_w capacity_kwh mode priority_soc_pct buffer_soc_pct buffer_start_soc_pct discharge_control grid_charge_active grid_charge_limit".split()
lpkeys="id title mode charge_power_w connected charging enabled vehicle_name vehicle_soc_pct vehicle_range_km limit_soc_pct effective_limit_soc_pct effective_plan_soc_pct limit_energy_kwh charged_energy_wh min_current_a max_current_a phases_configured phases_active plan_active plan_time plan_soc_pct smart_cost_active smart_cost_limit".split()
def blank(legacy):
    row=dict.fromkeys(sitekeys); row["battery"]=dict.fromkeys(batkeys); row["loadpoints"]=[]
    if legacy: row.update(pv_power_w=0,grid_power_w=0,home_power_w=0,smart_cost_available=False);row["battery"]["configured"]=False
    return row
def lp(i,legacy,**fields):
    r=dict.fromkeys(lpkeys);r["id"]=i
    if legacy:r.update(charge_power_w=0,connected=False,charging=False,enabled=False,plan_active=False,smart_cost_active=False)
    return r|fields
def wrap(l,c):
    return dict(legacy=l,canonical=c,read_only=True,synthetic=True,write_calls=0,trusted=False)
def req(body,**f):
    return dict(tool="get_energy_summary",arguments={},fixture=dict(method="GET",path="/api/state",status=200,response_body=body)|f)
def v(name,body,l,c): return dict(name=name,request=req(body),expected=wrap(l,c))
def error(name,request,kind="upstream"):return dict(name=name,request=request,expected=dict(error=kind,**({"status":502} if kind=="upstream" else {})))
E=[]
l=blank(True);l.update(site_title="Example Home",evcc_version="0.200.0",currency="EUR",pv_power_w=4200,grid_power_w=-1500,home_power_w=800,green_share_home_pct=100,green_share_loadpoints_pct=85,smart_cost_type="price",smart_cost_available=True,tariff_grid=.28,tariff_feedin=.08,tariff_co2=180)
l["battery"].update(configured=True,soc_pct=78,power_w=-1900,capacity_kwh=10.2,mode="normal",priority_soc_pct=60,buffer_soc_pct=80,buffer_start_soc_pct=90,discharge_control=True,grid_charge_active=False,grid_charge_limit=.15)
l["loadpoints"]=[lp(1,True,title="Garage Wallbox",mode="pv",charge_power_w=3600,connected=True,charging=True,enabled=True,vehicle_name="vehicle_1",vehicle_soc_pct=64,vehicle_range_km=250,limit_soc_pct=80,effective_limit_soc_pct=80,limit_energy_kwh=0,charged_energy_wh=12400,min_current_a=6,max_current_a=16,phases_configured=3,phases_active=3,plan_active=False,smart_cost_active=False)]
E.append(v("exact_public_seed",seed,l,copy.deepcopy(l)))
E.append(v("missing_metrics",{"loadpoints":[]},blank(True),blank(False)))
l=blank(True);c=blank(False)
for row in (l,c):
    row.update(pv_power_w=0,grid_power_w=0,home_power_w=0,autarky_home_ratio=0,autarky_loadpoints_ratio=1,smart_cost_available=False)
    row["battery"].update(configured=True,power_w=0,soc_pct=0)
    row["loadpoints"]=[lp(1,False,charge_power_w=0,connected=False,charging=False,enabled=False,vehicle_soc_pct=0,effective_plan_soc_pct=0,plan_active=False,smart_cost_active=False),lp(2,False,charge_power_w=-30,connected=True,charging=False,enabled=True,effective_plan_soc_pct=100,plan_active=False,smart_cost_active=False)]
E.append(v("two_rows_true_zero_signed_and_goals",{"pvPower":0,"gridPower":0,"homePower":0,"autarkyHome":0,"autarkyLoadpoints":1,"smartCostAvailable":False,"battery":{"power":0,"soc":0},"loadpoints":[{"chargePower":0,"connected":False,"charging":False,"enabled":False,"vehicleSoc":0,"effectivePlanSoc":0,"effectivePlanId":0,"planActive":False,"smartCostActive":False},{"chargePower":-30,"connected":True,"charging":False,"enabled":True,"effectivePlanSoc":100,"effectivePlanId":0,"planActive":False,"smartCostActive":False}]},l,c))
l=blank(True);c=blank(False);l["loadpoints"]=[lp(1,True,effective_plan_soc_pct=55)];c["loadpoints"]=[lp(1,False,effective_plan_soc_pct=55)]
E.append(v("plan_goal_not_measured_or_ready",{"loadpoints":[{"effectivePlanSoc":55,"effectivePlanId":0}]},l,c))
l=blank(True);c=blank(False);l["loadpoints"]=[lp(1,True,charge_power_w=None,vehicle_soc_pct="unknown"),lp(2,True,charge_power_w="wrong")];c["loadpoints"]=[lp(1,False),lp(2,False)]
l["home_power_w"]=None
E.append(v("explicit_null_and_invalid_vs_absent",{"homePower":None,"autarkyHome":-1,"autarkyLoadpoints":True,"loadpoints":[{"chargePower":None,"vehicleSoc":"unknown","effectivePlanSoc":101,"connected":None},{"chargePower":"wrong","effectivePlanSoc":"42","charging":1}]},l,c))
l=blank(True);c=blank(False)
for row in (l,c):row.update(pv_power_w=420.5,grid_power_w=-25.5)
E.append(v("nested_fallback",{"pv":{"power":420.5},"grid":{"power":-25.5},"loadpoints":[]},l,c))
l=blank(True);c=blank(False);l["pv_power_w"]=120;l["battery"].update(configured=True,power_w=-50,soc_pct=85);c["battery"]["configured"]=True
E.append(v("partial_aggregates_not_canonical",{"pv":[{"power":120},{}],"battery":[{"power":-50,"soc":85},{}],"loadpoints":[]},l,c))
l=blank(True);c=blank(False)
for row in (l,c):row["battery"].update(configured=True,power_w=0,soc_pct=60.1,capacity_kwh=10)
E.append(v("complete_battery_sum_and_rounded_average",{"batteryCapacity":10,"battery":[{"power":100,"soc":60.1},{"power":-100,"soc":60.1}],"loadpoints":[]},l,c))
l=blank(True);c=blank(False);l["battery"]["configured"]=False;c["battery"]["configured"]=False
E.append(v("empty_arrays",{"pv":[],"battery":[],"loadpoints":[]},l,c))
l=blank(True);c=blank(False);l["battery"].update(configured=True,soc_pct=77,power_w=0,capacity_kwh=10);c["battery"].update(configured=True,soc_pct=77,power_w=0,capacity_kwh=10)
E.append(v("battery_top_level_precedence",{"batterySoc":77,"batteryPower":0,"batteryCapacity":10,"battery":{"soc":1,"power":2,"capacity":3},"loadpoints":[]},l,c))
l=blank(True);c=blank(False);l["pv_power_w"]=0;c["pv_power_w"]=0
E.append(v("explicit_pv_zero_over_nested",{"pvPower":0,"pv":[{"power":100}],"loadpoints":[]},l,c))
for name,b in [("missing_loadpoints",{}),("null_loadpoints",{"loadpoints":None}),("wrong_loadpoints",{"loadpoints":{}}),("bad_row",{"loadpoints":[3]}),("wrong_body",[])]:E.append(error(name,req(b)))
E.append(error("bad_status",req({"loadpoints":[]},status=503)))
E.append(error("wrong_method",req({"loadpoints":[]},method="PUT"),"validation"))
E.append(error("wrong_path",req({"loadpoints":[]},path="/api/other"),"validation"))
E.append(error("wrong_tool",req({"loadpoints":[]})|{"tool":"set_mode"},"validation"))
E.append(error("extra_args",req({"loadpoints":[]})|{"arguments":{"mode":"now"}},"validation"))
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="generate":
        (ROOT/"shared-vectors.json").write_text(json.dumps(E,indent=2)+"\n")
        with (ROOT/"native-tests.fragment").open("w") as out:
            for e in E:
                body=json.dumps(e["request"],separators=(",",":"),ensure_ascii=True)
                name=e["name"]
                out.write(f'test "energy_{name}" {{\n    let data:[u8]=r#"{body}"#\n    let r=handle(data)\n')
                target=json.dumps(e["expected"],separators=(",",":"),ensure_ascii=True)
                out.write(f'    assert same_json(r,r#"{target}"#)\n')
                out.write("}\n")
        print(len(E),"shared explicit expected vectors")
    else:
        binary=Path(sys.argv[1]).resolve()
        expected=json.loads((ROOT/"shared-vectors.json").read_text())
        assert expected==E
        wire="".join(json.dumps(e["request"],separators=(",",":"))+"\n" for e in E)
        r=subprocess.run([binary],input=wire,text=True,capture_output=True,timeout=25,check=True)
        lines=r.stdout.splitlines();assert len(lines)==len(E),(len(lines),r.stderr)
        for e,line in zip(E,lines):
            got=json.loads(line)
            assert got==e["expected"],(e["name"],got,e["expected"])
            print("PASS",e["name"])
        print(f"{len(E)}/{len(E)} actual native process full JSON comparisons passed")
