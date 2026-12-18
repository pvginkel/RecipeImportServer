// Tests RecipeImportServer's backend in a Kubernetes Job, then builds the recipe-import-server
// image and pins it into RecipeImportDeploy, which Argo CD syncs to prd.
//
// The image is built from the tree the suite passed on, so `latest` is tagged at build time and
// there is no promote stage.
//
// Controller config:
//   - Job: RecipeImportServer
//   - SCM: pvginkel/RecipeImportServer, branch main
//   - Script Path: Jenkinsfile

library identifier: 'JenkinsPipelineUtils', changelog: false

pipeline {
    agent {
        kubernetes {
            inheritFrom 'jenkins-agent kaniko'
            yamlMergeStrategy merge()
            yaml podYaml(templates: ['k8s'])
        }
    }

    options {
        disableConcurrentBuilds(abortPrevious: true)
        skipDefaultCheckout()
        timeout(time: 60, unit: 'MINUTES')
        timestamps()
    }

    triggers {
        githubPush()
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Test') {
            steps {
                script {
                    modernApp.test(
                        job: 'recipe-import-server-validation',
                        install: 'uv sync --locked --no-dev',
                        run: 'uv run --no-sync',
                        suites: ['backend'],
                        services: [],
                        env: [
                            // CI is the tst tier; under testing STAGE would default to local-tst.
                            STAGE: 'tst',
                        ],
                        secrets: [],
                    )
                }
            }
        }

        stage('Build recipe-import-server image') {
            steps {
                container('kaniko') {
                    script {
                        helmCharts.kaniko2(
                            dockerfile: 'backend/Dockerfile',
                            context: 'backend',
                            destinations: [
                                "registry:5000/recipe-import-server:${currentBuild.number}",
                                'registry:5000/recipe-import-server:latest',
                            ]
                        )
                    }
                }
            }
        }

        stage('Write image pins') {
            steps {
                container('k8s') {
                    script {
                        cicd.writeVersionPins(repo: 'pvginkel/RecipeImportDeploy', pins: [
                            'config/prd/values.yaml': [
                                'images.recipeImportServer': ":${currentBuild.number}",
                            ],
                        ])
                    }
                }
            }
        }
    }
}
