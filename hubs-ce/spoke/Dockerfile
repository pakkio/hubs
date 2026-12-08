FROM docker.io/hubsfoundation/spoke@sha256:4c071b3184263a1fd53be0964bbd9fd1aa56fc21eba468c73f58e64d6b1f0ff2
ARG HOST
COPY patch.sh /tmp/patch.sh
RUN sh /tmp/patch.sh "$HOST" && rm /tmp/patch.sh
