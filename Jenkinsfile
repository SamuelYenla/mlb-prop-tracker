pipeline {
    agent any

    environment {
        // Replace this with the lowercase username for your Docker Hub account.
        DOCKERHUB_USERNAME = 'samscodejourney'
    }

    stages {
        stage('Checkout') {
            steps {
                // The Pipeline job's SCM settings provide the repository and credentials.
                checkout scm
            }
        }

        stage('Build Docker Image') {
            steps {
                sh '''
                    docker build -t "$DOCKERHUB_USERNAME/mlb-prop-tracker:$BUILD_NUMBER" .
                    docker tag "$DOCKERHUB_USERNAME/mlb-prop-tracker:$BUILD_NUMBER" \
                        "$DOCKERHUB_USERNAME/mlb-prop-tracker:latest"
                '''
            }
        }

        stage('Push to Docker Hub') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-credentials',
                    usernameVariable: 'DOCKERHUB_USER',
                    passwordVariable: 'DOCKERHUB_TOKEN'
                )]) {
                    sh '''
                        set +x
                        trap 'docker logout >/dev/null 2>&1 || true' EXIT
                        echo "$DOCKERHUB_TOKEN" | docker login \
                            --username "$DOCKERHUB_USER" --password-stdin
                        docker push "$DOCKERHUB_USERNAME/mlb-prop-tracker:$BUILD_NUMBER"
                        docker push "$DOCKERHUB_USERNAME/mlb-prop-tracker:latest"
                    '''
                }
            }
        }
    }
}
