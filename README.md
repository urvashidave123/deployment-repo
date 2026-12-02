# FastAPI + MongoDB + Jenkins + Docker + AWS EC2

Beginner-friendly CI/CD starter. Jenkins and Docker run directly on one Ubuntu EC2 host. The FastAPI app runs in a Docker container on that host.

## 1. MongoDB Atlas

1. Create an application database user with a strong password and least-privilege read/write access to the application database.
2. In Atlas Network Access, allow the EC2 Elastic IP (or current public IP for a temporary lab).
3. Copy the Python connection string and replace the username, password and cluster host. URL-encode special characters in the password.
4. Never commit the connection string to GitHub.

## 2. Create EC2

Suggested learning instance: Ubuntu Server 24.04 LTS, `t3.medium` (4 GiB RAM) as a starting point, 50 GiB gp3 disk. Use `t3.large` if builds run out of memory. An Elastic IP keeps the address stable.

Security Group inbound rules:
- TCP 22 SSH: My IP only
- TCP 8080 Jenkins: My IP only
- TCP 8000 API: My IP only for initial testing
- Do not open MongoDB port 27017 on EC2.

Connect: `ssh -i your-key.pem ubuntu@EC2_PUBLIC_IP`

## 3. Install Docker

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg git unzip
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<DOCKERREPO
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
DOCKERREPO
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker run hello-world
```

## 4. Install Jenkins LTS and Java 21

```bash
sudo apt install -y fontconfig openjdk-21-jre
java -version
sudo wget -O /etc/apt/keyrings/jenkins-keyring.asc https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key
echo "deb [signed-by=/etc/apt/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" | sudo tee /etc/apt/sources.list.d/jenkins.list >/dev/null
sudo apt update
sudo apt install -y jenkins
sudo systemctl enable --now jenkins
sudo systemctl status jenkins
```

Open `http://EC2_PUBLIC_IP:8080` from your allowed IP. Get the initial password with:

```bash
sudo cat /var/lib/jenkins/secrets/initialAdminPassword
```

Paste it into the setup wizard, install suggested plugins, and create an administrator account.

## 5. Give Jenkins Docker access

```bash
sudo usermod -aG docker jenkins
sudo systemctl restart jenkins
sudo -u jenkins docker version
sudo -u jenkins docker ps
```

If permission is denied, check `id jenkins` and restart Jenkins. **Security:** docker-group access is effectively root access to EC2. Only trusted administrators and trusted pipeline code should have this permission. For production, isolate Jenkins and use a restricted deployment agent/role.

## 6. Push project files to GitHub

Create a repository (for example `fastapi-student-api`) and upload `main.py`, `requirements.txt`, `Dockerfile`, `Jenkinsfile`, `.dockerignore`, `.gitignore`, and `.env.example` to its root. Never upload `.env`, passwords, JWT secrets or private keys.

## 7. Add Jenkins credentials

Jenkins -> Manage Jenkins -> Credentials -> System -> Global credentials -> Add Credentials.

Create two **Secret text** credentials:
- ID `mongodb-url`: your complete MongoDB Atlas connection string
- ID `jwt-secret-key`: a new random JWT secret

Generate a secret on a trusted machine using `openssl rand -hex 32`. Do not paste secrets into the Jenkinsfile or GitHub. The credential IDs must match exactly.

## 8. Create a Jenkins Pipeline job

1. Dashboard -> New Item -> `fastapi-student-deployment` -> Pipeline.
2. Pipeline Definition: **Pipeline script from SCM**.
3. SCM: Git; enter your repository URL.
4. Branch: `*/main` (change if your default branch differs).
5. Script Path: `Jenkinsfile`; Save.
6. Under Build Triggers, enable Poll SCM with `H/2 * * * *` for a beginner lab. This polls approximately every two minutes and avoids exposing the Jenkins webhook endpoint publicly.
7. Click **Build Now** for the first run.

The pipeline checks out code, builds the Docker image, injects secrets from Jenkins Credentials into a temporary permission-restricted environment file, starts the container, checks `/ready`, and removes the temporary file.

## 9. Test

Open `http://EC2_PUBLIC_IP:8000/`, `http://EC2_PUBLIC_IP:8000/ready`, and `http://EC2_PUBLIC_IP:8000/docs` from an allowed IP.

Swagger test sequence:

1. `POST /register`: `{"username":"studentadmin","password":"Student@12345"}`
2. `POST /login` with the same values; copy `access_token`.
3. Click **Authorize** and paste the token (Swagger adds the Bearer prefix).
4. `POST /students`: `{"name":"Ravi","age":21,"course":"Python Full Stack"}`
5. Test `GET /students`, then use the returned `id` for GET, PUT and DELETE by ID.

## 10. Troubleshooting

```bash
sudo systemctl status jenkins
sudo journalctl -u jenkins -n 100 --no-pager
sudo systemctl status docker
sudo docker ps -a
sudo docker logs fastapi-students
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/ready
```

## Production hardening

Use HTTPS with a domain and reverse proxy/load balancer; keep Jenkins private behind VPN or restricted admin access; prefer AWS Secrets Manager with an EC2 IAM role; isolate Jenkins from the application host; add automated tests, image scanning, backups and monitoring; use a least-privilege MongoDB user and restrict Atlas network access to the EC2 egress IP. This single-EC2 setup is a learning environment, not a high-availability production architecture.
