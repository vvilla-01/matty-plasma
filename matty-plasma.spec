Name:           matty-plasma
Version:        0.34.0
Release:        1%{?dist}
Summary:        Native Mattermost and Mumble client for KDE Plasma and Plasma Bigscreen
License:        LicenseRef-Private AND BSD-3-Clause AND MIT AND Apache-2.0 AND Unicode-3.0 AND Unlicense AND LicenseRef-Fedora-Public-Domain AND CC-BY-SA-4.0
Source0:        %{name}-%{version}.tar.gz
Source1:        https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
BuildArch:      noarch
BuildRequires:  python3
BuildRequires:  coreutils
BuildRequires:  make
BuildRequires:  bzip2
BuildRequires:  selinux-policy-devel
Requires:       python3-libselinux
Requires:       (%{name}-selinux = %{version}-%{release} if selinux-policy-targeted)
Requires:       python3 >= 3.12
Requires:       python3-pyside6 >= 6.8
Requires:       python3-cryptography
Requires:       python3-protobuf >= 6.33.5
Requires:       python3-gobject
Requires:       qt6-qtdeclarative
Requires:       qt6-qtsvg
Requires:       qt6-qtwebsockets
Requires:       qt6-qtmultimedia
Requires:       /usr/bin/ffmpeg
Requires:       /usr/bin/ffprobe
Requires:       kf6-kirigami
Requires:       kf6-syntax-highlighting
Requires:       kf6-knotifications
Requires:       kf6-qqc2-desktop-style
Requires:       breeze-icon-theme
Requires:       libsecret
Requires:       openssl
Requires:       opus
Requires:       vosk-api-devel
Requires:       pulseaudio-utils
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       gstreamer1-plugins-bad-free
Requires:       gstreamer1-plugins-bad-free-libs
Requires:       libnice-gstreamer1
Recommends:     qt6-qtwebengine
Suggests:       plasma-bigscreen
Suggests:       gstreamer1-plugin-openh264

%description
Native Qt Quick client with chat, offline US English dictation, direct Mumble,
Matty Plugin integration, Bigscreen remote navigation and an offline editor
for Qubes templates.

%package selinux
Summary:        Targeted SELinux policy for Matty Plasma
%selinux_requires_min
Requires:       selinux-policy-targeted
Requires(postun): policycoreutils
Requires(postun): libselinux-utils

%description selinux
Confine the packaged Matty Plasma client in a dedicated application domain.
Install this module in the same transaction as the application on Fedora.

%prep
echo "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498  %{SOURCE1}" | sha256sum --check -
%setup -q

%build
%{!?_selinux_devel:%global _selinux_devel %{_datadir}/selinux/devel}
make -C selinux -f %{_selinux_devel}/Makefile SHAREDIR=%{_selinux_devel}/.. matty_plasma.pp
bzip2 -9 -c selinux/matty_plasma.pp > matty_plasma.pp.bz2

%install
PREFIX=%{_prefix} DESTDIR=%{buildroot} ./install.sh
python3 -IB -m zipfile -e "%{SOURCE1}" "%{buildroot}%{_datadir}/matty-plasma-speech"
install -m 0755 selinux/launcher.py %{buildroot}%{_bindir}/matty-plasma
install -Dm0644 data/ceo.villa.MattyPlasma.Autostart.desktop %{buildroot}%{_sysconfdir}/xdg/autostart/ceo.villa.MattyPlasma.Autostart.desktop
install -Dm0644 data/ceo.villa.MattyPlasma.Push.service %{buildroot}%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.Push.service
install -Dm0644 data/ceo.villa.MattyPlasma.VacuumTube.service %{buildroot}%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.VacuumTube.service
install -Dm0644 data/ceo.villa.MattyPlasma.Qubes.service %{buildroot}%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.Qubes.service
install -Dm0644 data/qubes.py %{buildroot}%{_libexecdir}/matty-plasma-qubes
install -Dm0644 data/vacuumtube.py %{buildroot}%{_libexecdir}/matty-plasma-vacuumtube
install -Dm0644 selinux/sso.py %{buildroot}%{_datadir}/matty-plasma/tools/sso.py
install -Dm0755 selinux/browser_entry.py %{buildroot}%{_libexecdir}/matty-plasma-sso
install -Dm0644 matty_plasma.pp.bz2 %{buildroot}%{_datadir}/selinux/packages/matty_plasma.pp.bz2
install -Dm0644 tools/audit_matty.py %{buildroot}%{_datadir}/matty-plasma/tools/audit_matty.py
install -Dm0644 tools/check_selinux.py %{buildroot}%{_datadir}/matty-plasma/tools/check_selinux.py
install -Dm0644 tools/check_matty_policy.py %{buildroot}%{_datadir}/matty-plasma/tools/check_matty_policy.py
sed -i 's|^Exec=matty-plasma|Exec=%{_bindir}/matty-plasma|' %{buildroot}%{_datadir}/applications/ceo.villa.MattyPlasma.desktop %{buildroot}%{_datadir}/kio/servicemenus/matty-plasma-share.desktop

%pre selinux
%selinux_relabel_pre

%post selinux
%selinux_modules_install %{_datadir}/selinux/packages/matty_plasma.pp.bz2

%postun selinux
%selinux_modules_uninstall matty_plasma

%posttrans selinux
%selinux_relabel_post
if selinuxenabled && test -e %{_bindir}/matty-plasma; then
    restorecon -R %{_bindir}/matty-plasma %{_datadir}/matty-plasma %{_libexecdir}/matty-plasma-sso
fi

%files selinux
%{_datadir}/selinux/packages/matty_plasma.pp.bz2

%files
%license data/vosk-model-LICENSE
%doc README.md docs
%{_sysconfdir}/xdg/autostart/ceo.villa.MattyPlasma.Autostart.desktop
%{_bindir}/matty-plasma
%{_libexecdir}/matty-plasma-sso
%{_libexecdir}/matty-plasma-vacuumtube
%{_libexecdir}/matty-plasma-qubes
%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.Qubes.service
%{_datadir}/matty-plasma
%{_datadir}/matty-plasma-speech
%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.Push.service
%{_datadir}/dbus-1/services/ceo.villa.MattyPlasma.VacuumTube.service
%{_datadir}/kio/servicemenus/matty-plasma-share.desktop
%{_datadir}/applications/ceo.villa.MattyPlasma.desktop
%{_datadir}/icons/hicolor/*x*/apps/ceo.villa.MattyPlasma.png
%{_datadir}/icons/hicolor/scalable/apps/ceo.villa.MattyPlasma.svg
%{_datadir}/metainfo/ceo.villa.MattyPlasma.metainfo.xml
%{_datadir}/knotifications6/matty-plasma.notifyrc
