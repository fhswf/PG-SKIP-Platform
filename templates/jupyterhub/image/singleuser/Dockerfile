ARG BASE_IMAGE=quay.io/jupyter/minimal-notebook:latest
ARG INSTALL_COLLABORATION=false
FROM ${BASE_IMAGE}

ARG INSTALL_COLLABORATION

USER root
RUN echo 'de_DE.UTF-8 UTF-8' >> /etc/locale.gen \
    && locale-gen \
    && python -m pip install --no-cache-dir jupyterlab-language-pack-de-DE \
    && locale -a | grep -qi '^de_DE\.utf8$'

RUN if [ "${INSTALL_COLLABORATION}" = "true" ]; then \
      python -m pip install --no-cache-dir "jupyter-collaboration>=4.1,<5" \
      && python -c "import importlib.metadata as m; import jupyter_server_ydoc; print(m.version('jupyter-collaboration'))"; \
    elif [ "${INSTALL_COLLABORATION}" != "false" ]; then \
      echo "INSTALL_COLLABORATION must be true or false" >&2; exit 1; \
    fi

COPY --chown=${NB_UID}:${NB_GID} sample/ /opt/skip-samples/
RUN python -m py_compile /opt/skip-samples/*.py \
    && python /opt/skip-samples/Kalkulation.py \
    && python /opt/skip-samples/Analyse.py

ENV LANG=de_DE.UTF-8 \
    LC_ALL=de_DE.UTF-8

USER ${NB_UID}
