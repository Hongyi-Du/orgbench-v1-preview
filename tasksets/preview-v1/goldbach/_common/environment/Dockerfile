# One Goldbach tree task. Every layer above "COPY tree" is the same for every tree,
# so the trees share them. The community library: github.com/CGandGameEngineLearner/goldbach-proofs (Apache-2.0), pinned.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 ELAN_HOME=/opt/elan PATH=/opt/elan/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git python3 \
 && rm -rf /var/lib/apt/lists/* && useradd -m -s /bin/bash agent \
 && mkdir -p /opt/elan /workspace && chown agent:agent /opt/elan /workspace
USER agent
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -o /tmp/elan-init.sh \
 && sh /tmp/elan-init.sh -y --no-modify-path --default-toolchain leanprover/lean4:v4.36.0 && rm /tmp/elan-init.sh
RUN git init -q /tmp/src && git -C /tmp/src remote add origin https://github.com/CGandGameEngineLearner/goldbach-proofs.git \
 && git -C /tmp/src fetch -q --depth 1 origin dad2881e1598894d36fc555ea15650d76770f461 \
 && git -C /tmp/src checkout -q FETCH_HEAD && mv /tmp/src/lean /workspace/lean && rm -rf /tmp/src
WORKDIR /workspace/lean
RUN lake exe cache get && rm -rf /home/agent/.cache/mathlib && lake build checklemma ResearchSupport.Defs \
 && git config --global user.email member@orgbench.local && git config --global user.name member \
 && git config --global safe.directory '*'
# No git history here: this layer still holds every proof. prepare.py makes the repository after the tree's proofs are gone.
COPY --chown=agent:agent tree /opt/tree
RUN python3 /opt/tree/prepare.py
WORKDIR /workspace
