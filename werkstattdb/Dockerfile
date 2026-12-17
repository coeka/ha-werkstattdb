ARG BUILD_FROM
FROM ${BUILD_FROM} AS whisper-builder

RUN apk add --no-cache build-base cmake git
RUN git clone --depth 1 https://github.com/ggml-org/whisper.cpp.git /tmp/whisper.cpp \
    && cmake -S /tmp/whisper.cpp -B /tmp/whisper.cpp/build -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_BUILD_SERVER=OFF -DBUILD_SHARED_LIBS=OFF -DGGML_OPENMP=OFF \
    && cmake --build /tmp/whisper.cpp/build --config Release -j1

FROM ${BUILD_FROM}
RUN apk add --no-cache python3 py3-pip libstdc++ tesseract-ocr tesseract-ocr-data-deu tesseract-ocr-data-eng

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /app/requirements.txt

COPY --from=whisper-builder /tmp/whisper.cpp/build/bin/whisper-cli /usr/local/bin/whisper-cli
COPY app/ /app/
COPY run.sh /
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
