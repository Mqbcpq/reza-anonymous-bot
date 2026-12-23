FROM ubuntu:24.04 AS builder

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    cmake \
    gperf \
    git \
    libssl-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --recurse-submodules https://github.com/tdlib/telegram-bot-api.git /src/telegram-bot-api \
    && cmake -S /src/telegram-bot-api -B /src/telegram-bot-api/build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /src/telegram-bot-api/build --target install --parallel 2

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libssl3 \
    zlib1g \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /var/lib/telegram-bot-api/files /tmp/telegram-bot-api

COPY --from=builder /usr/local/bin/telegram-bot-api /usr/local/bin/telegram-bot-api

EXPOSE 8081

CMD ["sh", "-c", "exec telegram-bot-api --api-id=\"$TELEGRAM_API_ID\" --api-hash=\"$TELEGRAM_API_HASH\" --local --dir=/var/lib/telegram-bot-api --files-dir=/var/lib/telegram-bot-api/files --temp-dir=/tmp/telegram-bot-api --http-port=8081 --http-ip-address=0.0.0.0"]
