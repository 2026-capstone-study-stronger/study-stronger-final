import json,http.server,re,random,sys
sys.path.insert(0,'mock/bank/classify')
cat=json.load(open('mock/bank/classify/catalog.json'))
C=[(c,u,x['code']) for c,us in cat['courses'].items() for u,d in us.items() for x in d['concepts']]
files={};batches={}
def answer(i):
    c,u,code=C[i%len(C)]
    o={"readable":True,"notReadableReason":None,"problemSummary":"요약","course":c,"unitCode":u,"primaryConcept":code,
       "supportingConcepts":[],"solutionPaths":[{"description":"d","requiredConcepts":[code]}],"requiredCompleteness":"COMPLETE",
       "difficultyEstimate":"MEDIUM","evidence":"e","hintDisagrees":False,"outOfScopeReason":None}
    if i%7==3: o["course"]="OUT_OF_SCOPE"
    if i%7==5: o["unitCode"]="BAD" if False else o["unitCode"]; o["supportingConcepts"]=[code]  # 검증 실패
    return {"status":"completed","model":"mock","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(o)}]}],
            "usage":{"input_tokens":3000,"input_tokens_details":{"cached_tokens":2000},"output_tokens":700}}
n=[0]
LIM=int(sys.argv[1]) if len(sys.argv)>1 else 3
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,obj,ct="application/json"):
        b=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.send_response(200);self.send_header("Content-Type",ct);self.send_header("Content-Length",len(b));self.end_headers();self.wfile.write(b)
    def do_POST(self):
        body=self.rfile.read(int(self.headers["Content-Length"]))
        if self.path=="/v1/responses":
            j=json.loads(body); assert j["text"]["format"]["strict"]; n[0]+=1; return self.send(answer(n[0]))
        if self.path=="/v1/files":
            fid=f"file-{len(files)}"; m=re.search(rb'\r\n\r\n(\{.*\})\r\n--',body,re.S)
            files[fid]=body.split(b'application/jsonl\r\n\r\n',1)[1].rsplit(b'\r\n--',1)[0]; return self.send({"id":fid})
        if self.path=="/v1/batches":
            j=json.loads(body); bid=f"batch-{len(batches)}"; out=[]
            for k,l in enumerate(files[j["input_file_id"]].decode().splitlines()):
                r=json.loads(l); out.append(json.dumps({"custom_id":r["custom_id"],"response":{"status_code":200,"body":answer(k)},"error":None}))
            if len(out)>LIM: batches[bid]={"id":bid,"status":"failed","request_counts":{"total":0,"completed":0,"failed":0},"errors":{"data":[{"code":"token_limit_exceeded","message":"Enqueued token limit reached"}]}}; return self.send({"id":bid,"status":"validating"})
            files[bid+"-out"]="\n".join(out).encode(); batches[bid]={"id":bid,"status":"completed","output_file_id":bid+"-out","request_counts":{"total":len(out),"completed":len(out),"failed":0}}
            return self.send({"id":bid,"status":"validating"})
    def do_GET(self):
        m=re.match(r"/v1/batches/(.+)",self.path)
        if m: return self.send(batches[m.group(1)])
        m=re.match(r"/v1/files/(.+)/content",self.path)
        if m: return self.send(files[m.group(1)],"application/octet-stream")
http.server.HTTPServer(("127.0.0.1",8765),H).serve_forever()
