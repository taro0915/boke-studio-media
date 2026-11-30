import os,requests,json
tok=os.environ["IG_ACCESS_TOKEN"]
st=json.load(open("studio/story_state.json"))
for k,v in list(st["posted"].items())[-6:]:
    r=requests.get(f"https://graph.facebook.com/v24.0/{v['media_id']}/comments",params={"fields":"text,timestamp","limit":50,"access_token":tok},timeout=60).json()
    print("==",k,v.get('no'),len(r.get("data",[])))
    for c in r.get("data",[]): print("  -",c["text"][:120].replace("\n"," "))
