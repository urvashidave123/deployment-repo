pipeline {
    agent any
    options { timestamps(); disableConcurrentBuilds() }
    environment {
        APP_CONTAINER = 'fastapi-students'
        IMAGE_NAME = 'fastapi-students'
        APP_PORT = '8000'
    }
    stages {
        stage('Checkout') {
            steps { checkout scm }
        }
        stage('Build Docker Image') {
            steps {
                sh '''
                    set -eu
                    docker build --pull -t ${IMAGE_NAME}:${BUILD_NUMBER} .
                    docker tag ${IMAGE_NAME}:${BUILD_NUMBER} ${IMAGE_NAME}:latest
                '''
            }
        }
        stage('Test Application Syntax') {
            steps {
                sh 'docker run --rm ${IMAGE_NAME}:${BUILD_NUMBER} python -m compileall -q main.py'
            }
        }
        stage('Deploy to EC2') {
            steps {
                withCredentials([
                    string(credentialsId: 'mongodb-url', variable: 'MONGODB_URL'),
                    string(credentialsId: 'jwt-secret-key', variable: 'JWT_SECRET_KEY')
                ]) {
                    sh '''
                        set -eu
                        set +x
                        umask 077
                        printf 'MONGODB_URL=%s\nJWT_SECRET_KEY=%s\nJWT_ALGORITHM=HS256\nJWT_EXPIRY_MINUTES=30\nDATABASE_NAME=college_db\n' "$MONGODB_URL" "$JWT_SECRET_KEY" > .deploy.env
                        docker rm -f "$APP_CONTAINER" >/dev/null 2>&1 || true
                        docker run -d --name "$APP_CONTAINER" --restart unless-stopped \
                          --env-file .deploy.env -p "${APP_PORT}:8000" "${IMAGE_NAME}:${BUILD_NUMBER}"
                        READY=0
                        for attempt in $(seq 1 20); do
                            if curl --fail --silent http://127.0.0.1:${APP_PORT}/ready >/dev/null; then READY=1; break; fi
                            sleep 3
                        done
                        if [ "$READY" -ne 1 ]; then
                            echo 'Readiness check failed.'
                            docker logs "$APP_CONTAINER" || true
                            docker rm -f "$APP_CONTAINER" || true
                            exit 1
                        fi
                        echo 'Deployment successful.'
                    '''
                }
            }
        }
    }
    post {
        always { sh 'rm -f .deploy.env || true' }
    }
}
