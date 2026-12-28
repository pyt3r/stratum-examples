FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /app
ARG PACKAGE_INDEX_URL
ARG PACKAGE_VERSION
RUN pip install --no-cache-dir --index-url "${PACKAGE_INDEX_URL}" \
      --extra-index-url https://pypi.org/simple \
      "notes==${PACKAGE_VERSION}"
ARG IMAGE_VERSION
LABEL org.opencontainers.image.version=$IMAGE_VERSION \
      io.stratum.package.name=notes \
      io.stratum.package.version=$PACKAGE_VERSION
ENV NOTES_DATA=/data
ENV NOTES_HOST=0.0.0.0
ENV NOTES_PORT=8080
EXPOSE 8080
CMD ["python", "-m", "notes"]
