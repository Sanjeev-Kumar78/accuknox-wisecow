FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/usr/games:${PATH}"

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        bash \
        cowsay \
        fortune-mod \
        fortunes-min \
        netcat-openbsd \
        python3 && \
    rm -rf /var/lib/apt/lists/* && \
    useradd -m -u 10001 -s /bin/bash wisecow

WORKDIR /app

COPY wisecow.sh .
COPY scripts/ ./scripts/
RUN sed -i 's/\r$//' wisecow.sh && \
    chmod +x wisecow.sh && \
    chown -R wisecow:wisecow /app

USER wisecow

EXPOSE 4499 8080

CMD ["./wisecow.sh"]
