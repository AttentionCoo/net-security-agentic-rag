ARG BASE_IMAGE_REGISTRY=docker.io/library
FROM ${BASE_IMAGE_REGISTRY}/maven:3.9-eclipse-temurin-21-alpine AS builder
ARG MAVEN_MIRROR_URL=https://repo.maven.apache.org/maven2
ARG MAVEN_OPTS
WORKDIR /app
COPY pom.xml maven-settings.xml ./
COPY src ./src
RUN --mount=type=cache,target=/root/.m2 mvn -B -s maven-settings.xml package

FROM ${BASE_IMAGE_REGISTRY}/eclipse-temurin:21-jre-alpine
WORKDIR /app
COPY --from=builder /app/target/*.jar app.jar
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "app.jar"]
