FROM python:3.12-slim

ARG JUPYTERHUB_VERSION=5.3.0
ARG KUBESPAWNER_VERSION=7.0.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm \
    && npm install --global configurable-http-proxy@4.6.3 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir \
      "jupyterhub==${JUPYTERHUB_VERSION}" \
      "jupyterhub-kubespawner==${KUBESPAWNER_VERSION}" \
      -r /tmp/requirements.txt

WORKDIR /srv/jupyterhub
COPY jupyterhub_config.py /srv/jupyterhub/jupyterhub_config.py
RUN python -m py_compile /srv/jupyterhub/jupyterhub_config.py
RUN mkdir -p /data && chown -R 1000:1000 /data /srv/jupyterhub

USER 1000
EXPOSE 8000
CMD ["jupyterhub", "-f", "/srv/jupyterhub/jupyterhub_config.py"]
