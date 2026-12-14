# FinLogix Austral SpA - Plataforma Multi-AZ DevSecOps (TI3062)

Infraestructura como Código (AWS CloudFormation), aplicaciones contenedorizadas no-root (`LogixPortal` + `LogixPay-API`) y pipeline DevSecOps en GitHub Actions con 3 Security Gates Shift-Left (`Gitleaks`, `cfn-lint` + `Checkov`, `Trivy`).

## Estructura

- `frontend/`: `LogixPortal` servido con Nginx no-root (`nginxinc/nginx-unprivileged:1.27-alpine`, puerto `8080`).
- `backend/`: `LogixPay-API` en Python/Flask no-root (puerto `5000`) con rutas `GET /health`, `POST /api/v1/auth/login` y `GET /api/v1/liquidaciones`. Lee secretos desde AWS SSM Parameter Store (`SecureString`).
- `infra/template.yaml`: VPC `10.20.0.0/16`, subredes en `us-east-1a` y `us-east-1b`, ALB, Target Groups, 2 nodos EC2, Security Groups encadenados (`SG-ALB` -> `SG-App`), IAM Instance Profile, S3 cifrado/versionado con bloqueo público y CloudTrail.
- `.github/workflows/devsecops.yml`: Pipeline CI/CD con los 3 Security Gates y despliegue automático en AWS CloudFormation.

## Configuración previa en GitHub

1. Crear el repositorio en GitHub (puede ser público o privado porque las imágenes se alojan en **Amazon ECR** y las instancias EC2 las descargan usando `LabInstanceProfile` con `AmazonEC2ContainerRegistryReadOnly`).
2. En **Settings -> Secrets and variables -> Actions -> Secrets**, agregar:
   - `AWS_ACCESS_KEY_ID` (desde AWS Academy -> *AWS Details*)
   - `AWS_SECRET_ACCESS_KEY`
   - `AWS_SESSION_TOKEN`
   - `APP_DEMO_PASSWORD` (obligatorio: clave de acceso para `transporte.sur` que se carga cifrada en AWS SSM `SecureString`, nunca en el código).
   - *(Opcional)* `APP_JWT_SECRET` (si no se define, el workflow genera una llave aleatoria de 256 bits y la guarda en SSM `SecureString`).
3. *(Opcional)* En **Settings -> Secrets and variables -> Actions -> Variables**:
   - `ENABLE_CLOUDTRAIL`: `true` por defecto (cambiar a `false` solo si el laboratorio restringe `cloudtrail:CreateTrail`).

> **Nota CLI local:** en tu PC usa `--profile LuisJ` (o `$env:AWS_PROFILE="LuisJ"` en PowerShell) para consultas locales de CloudFormation, SSM o CloudTrail. Para la Prueba 3 (bloqueo de IAM/S3 desde EC2), puedes conectarte a una instancia mediante **AWS Systems Manager Session Manager** (habilitado en `LabInstanceProfile`, sin abrir puerto 22).

## Subida inicial

```bash
git init
git add .
git commit -m "feat: arquitectura Multi-AZ CloudFormation y pipeline DevSecOps"
git branch -M main
git remote add origin https://github.com/<TU_USUARIO>/<TU_REPO>.git
git push -u origin main
```

## Verificación operativa (Paso 4)

Usando el valor `AlbDnsUrl` impreso al final del workflow:

```bash
curl -i http://<ALB_DNS>/
curl -i http://<ALB_DNS>/health
TOKEN=$(curl -s -X POST http://<ALB_DNS>/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"transporte.sur","password":"<TU_CLAVE_SSM>"}' | jq -r .token)
curl -i http://<ALB_DNS>/api/v1/liquidaciones -H "Authorization: Bearer $TOKEN"
```
