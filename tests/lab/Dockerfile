FROM debian:bookworm-slim
COPY webmin.deb /tmp/
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /tmp/webmin.deb dpkg-dev && rm /tmp/webmin.deb
COPY packages.sh /tmp/
RUN sh /tmp/packages.sh
CMD ["sleep","infinity"]
