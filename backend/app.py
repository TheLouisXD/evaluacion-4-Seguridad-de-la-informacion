import datetime
import hmac
import os
import urllib.request
from functools import lru_cache

import boto3
import jwt
from flask import Flask, jsonify, request

app = Flask(__name__)

AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
SSM_JWT_PARAM = os.getenv("SSM_JWT_PARAM", "/finlogix/jwt-secret")
SSM_PASS_PARAM = os.getenv("SSM_PASS_PARAM", "/finlogix/demo-password")

LIQUIDACIONES_DB = [
    {
        "id": "LIQ-2026-001",
        "cliente_id": "CL-SUR-01",
        "guia_despacho": "GDE-88412",
        "ruta": "Concepción -> Temuco",
        "monto_clp": 1850000,
        "estado": "Autorizada",
    },
    {
        "id": "LIQ-2026-002",
        "cliente_id": "CL-SUR-01",
        "guia_despacho": "GDE-88459",
        "ruta": "Talcahuano -> Puerto Montt",
        "monto_clp": 2420000,
        "estado": "En validación",
    },
    {
        "id": "LIQ-2026-003",
        "cliente_id": "CL-CENTRO-02",
        "guia_despacho": "GDE-88501",
        "ruta": "San Antonio -> Talca",
        "monto_clp": 1390000,
        "estado": "Autorizada",
    },
]

USERS = {
    "transporte.sur": {"cliente_id": "CL-SUR-01", "role": "transportista"},
    "cliente.centro": {"cliente_id": "CL-CENTRO-02", "role": "cliente"},
}


@lru_cache(maxsize=1)
def get_instance_metadata():
    """Fetch EC2 instance-id and AZ via IMDSv2; fallback cleanly in local Docker."""
    try:
        tok_req = urllib.request.Request(
            "http://169.254.169.254/latest/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
        )
        with urllib.request.urlopen(tok_req, timeout=1) as resp:
            token = resp.read().decode("utf-8")

        def read_meta(path):
            req = urllib.request.Request(
                f"http://169.254.169.254/latest/meta-data/{path}",
                headers={"X-aws-ec2-metadata-token": token},
            )
            with urllib.request.urlopen(req, timeout=1) as resp:
                return resp.read().decode("utf-8")

        return read_meta("instance-id"), read_meta("placement/availability-zone")
    except Exception:
        return os.getenv("HOSTNAME", "local-node"), os.getenv("AZ_NAME", "local-az")


@lru_cache(maxsize=4)
def load_secret(param_name, env_fallback):
    """Read encrypted secret from AWS SSM Parameter Store at runtime via IAM Role."""
    local_val = os.getenv(env_fallback)
    if local_val:
        return local_val
    ssm = boto3.client("ssm", region_name=AWS_REGION)
    resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
    return resp["Parameter"]["Value"]


@app.route("/health", methods=["GET"])
@app.route("/api/v1/health", methods=["GET"])
def health():
    instance_id, az = get_instance_metadata()
    return jsonify(
        {
            "status": "ok",
            "service": "LogixPay-API",
            "instance_id": instance_id,
            "az": az,
        }
    ), 200


@app.route("/api/v1/auth/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    username = str(body.get("username", "")).strip()
    password = str(body.get("password", ""))

    user = USERS.get(username)
    try:
        expected_password = load_secret(SSM_PASS_PARAM, "LOCAL_DEMO_PASSWORD")
        jwt_secret = load_secret(SSM_JWT_PARAM, "LOCAL_JWT_SECRET")
    except Exception:
        return jsonify({"error": "No fue posible obtener credenciales desde SSM"}), 500

    if not user or not hmac.compare_digest(password, expected_password):
        return jsonify({"error": "Credenciales inválidas"}), 401

    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": username,
        "cliente_id": user["cliente_id"],
        "role": user["role"],
        "iat": now,
        "exp": now + datetime.timedelta(hours=1),
    }
    token = jwt.encode(payload, jwt_secret, algorithm="HS256")
    return jsonify(
        {
            "token": token,
            "cliente_id": user["cliente_id"],
            "role": user["role"],
        }
    ), 200


@app.route("/api/v1/liquidaciones", methods=["GET"])
def liquidaciones():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return jsonify({"error": "Token Bearer requerido"}), 401

    raw_token = auth_header.split(" ", 1)[1].strip()
    try:
        jwt_secret = load_secret(SSM_JWT_PARAM, "LOCAL_JWT_SECRET")
        claims = jwt.decode(raw_token, jwt_secret, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return jsonify({"error": "Token inválido o expirado"}), 401
    except Exception:
        return jsonify({"error": "Error al validar firma desde SSM"}), 500

    cliente_id = claims.get("cliente_id")
    scoped = [row for row in LIQUIDACIONES_DB if row["cliente_id"] == cliente_id]
    instance_id, az = get_instance_metadata()
    return jsonify(
        {
            "cliente_id": cliente_id,
            "served_by": instance_id,
            "az": az,
            "liquidaciones": scoped,
        }
    ), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
