# Tools for tools/package_signing.sh. Nothing secret goes into this image.
FROM registry.fedoraproject.org/fedora:45
RUN dnf -y install --setopt=install_weak_deps=0 rpm-sign createrepo_c gnupg2 gnupg2-verify python3 && dnf clean all
