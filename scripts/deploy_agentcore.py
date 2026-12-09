"""Deploy the GovEase harness to AgentCore Runtime (direct code deploy, no Docker/ECR).
Usage: python scripts/deploy_agentcore.py [--no-otel]   (needs AWS credentials in env)
Writes data/agentcore.json with the runtime ARN."""
import json, os, shutil, subprocess, sys, time, zipfile
from pathlib import Path
import boto3

ROOT = Path(__file__).resolve().parents[1]
REGION = os.environ.get("AWS_DEFAULT_REGION", "us-west-2")
NAME, ROLE = "govease_harness", "AgentCoreGovEaseRuntimeRole"
OTEL = "--no-otel" not in sys.argv
sts, iam = boto3.client("sts"), boto3.client("iam")
acct = sts.get_caller_identity()["Account"]
bucket = f"cdk-hnb659fds-assets-{acct}-{REGION}"  # only writable bucket for participants; we use prefix govease/
key = "govease/runtime.zip"

# 1. package (linux/arm64, python 3.12)
b = ROOT / "build"; shutil.rmtree(b, ignore_errors=True); pkg = b / "pkg"; pkg.mkdir(parents=True)
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--platform", "manylinux2014_aarch64",
                       "--python-version", "3.12", "--only-binary=:all:", "--implementation", "cp",
                       "--target", str(pkg), "-r", str(ROOT / "agentcore" / "requirements.txt")])
shutil.copytree(ROOT / "backend" / "app", pkg / "backend" / "app",
                ignore=shutil.ignore_patterns("__pycache__", "main.py", "scenarios.py"))
(pkg / "fixtures").mkdir()
for f in ("demo.json", "degree.png", "gpa-letter.png"):
    shutil.copy(ROOT / "fixtures" / f, pkg / "fixtures" / f)
shutil.copy(ROOT / "agentcore" / "main.py", pkg / "main.py")
zp = b / "runtime.zip"
with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
    for p in pkg.rglob("*"):
        if p.is_file():
            z.write(p, p.relative_to(pkg))
print("zip MB", round(zp.stat().st_size / 1e6, 1))
boto3.client("s3").upload_file(str(zp), bucket, key)

# 2. role (name must match AgentCore*, permissions boundary required by the workshop policy)
trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
         "Action": "sts:AssumeRole", "Condition": {"StringEquals": {"aws:SourceAccount": acct}}}]}
try:
    role_arn = iam.create_role(RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(trust),
                               PermissionsBoundary=f"arn:aws:iam::{acct}:policy/workshop-permissions-boundary")["Role"]["Arn"]
except iam.exceptions.EntityAlreadyExistsException:
    role_arn = iam.get_role(RoleName=ROLE)["Role"]["Arn"]
policy = {"Version": "2012-10-17", "Statement": [
    {"Effect": "Allow", "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:Converse",
                                   "bedrock:ListInferenceProfiles"], "Resource": "*"},
    {"Effect": "Allow", "Action": ["textract:AnalyzeDocument"], "Resource": "*"},
    {"Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams",
                                   "logs:DescribeLogGroups"], "Resource": "*"},
    {"Effect": "Allow", "Action": ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules",
                                   "xray:GetSamplingTargets"], "Resource": "*"},
    {"Effect": "Allow", "Action": "cloudwatch:PutMetricData", "Resource": "*"},
    {"Effect": "Allow", "Action": ["bedrock-agentcore:GetWorkloadAccessToken", "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
                                   "bedrock-agentcore:GetWorkloadAccessTokenForUserId"], "Resource": "*"}]}
iam.put_role_policy(RoleName=ROLE, PolicyName="govease-runtime", PolicyDocument=json.dumps(policy))
print("role", role_arn); time.sleep(10)  # IAM propagation

# 3. runtime
ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)
model = os.environ.get("BEDROCK_MODEL_ID", "")
if not model:
    sys.path.insert(0, str(ROOT / "backend"))
    from app.planners import discover_model_id
    model = discover_model_id(REGION)
art = {"codeConfiguration": {"code": {"s3": {"bucket": bucket, "prefix": key}}, "runtime": "PYTHON_3_12",
                             "entryPoint": (["opentelemetry-instrument", "main.py"] if OTEL else ["main.py"])}}
env = {"BEDROCK_MODEL_ID": model, "GOVEASE_ROOT": "/var/task" if False else "", "AGENT_OBSERVABILITY_ENABLED": "true"}
env = {k: v for k, v in env.items() if v}
existing = [r for r in ctl.list_agent_runtimes()["agentRuntimes"] if r["agentRuntimeName"] == NAME]
kw = dict(agentRuntimeArtifact=art, roleArn=role_arn, networkConfiguration={"networkMode": "PUBLIC"},
          environmentVariables=env, protocolConfiguration={"serverProtocol": "HTTP"})
if existing:
    rid = existing[0]["agentRuntimeId"]; ctl.update_agent_runtime(agentRuntimeId=rid, **kw)
else:
    rid = ctl.create_agent_runtime(agentRuntimeName=NAME, **kw)["agentRuntimeId"]
for _ in range(60):
    r = ctl.get_agent_runtime(agentRuntimeId=rid)
    print("status", r["status"]); 
    if r["status"] in ("READY", "CREATE_FAILED", "UPDATE_FAILED"):
        break
    time.sleep(8)
out = {"arn": r["agentRuntimeArn"], "id": rid, "status": r["status"], "otel": OTEL, "model": model, "region": REGION,
       "failure": r.get("failureReason")}
(ROOT / "data").mkdir(exist_ok=True)
(ROOT / "data" / "agentcore.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
