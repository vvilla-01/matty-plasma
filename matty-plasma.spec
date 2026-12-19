Name:           matty-plasma
Version:        0.3.1
Release:        1%{?dist}
Summary:        Native Mattermost and Mumble client for KDE Plasma and Plasma Bigscreen
License:        LicenseRef-Private AND BSD-3-Clause AND MIT AND Apache-2.0 AND Unicode-3.0 AND Unlicense
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3
Requires:       python3 >= 3.12
Requires:       python3-pyside6 >= 6.8
Requires:       python3-cryptography
Requires:       python3-protobuf >= 6.33.5
Requires:       python3-gobject
Requires:       qt6-qtdeclarative
Requires:       qt6-qtsvg
Requires:       qt6-qtwebsockets
Requires:       qt6-qtmultimedia
Requires:       kf6-kirigami
Requires:       kf6-syntax-highlighting
Requires:       kf6-knotifications
Requires:       kf6-qqc2-desktop-style
Requires:       breeze-icon-theme
Requires:       libsecret
Requires:       openssl
Requires:       opus
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       gstreamer1-plugins-bad-free
Requires:       gstreamer1-plugins-bad-free-libs
Requires:       libnice-gstreamer1
Recommends:     qt6-qtwebengine
Suggests:       plasma-bigscreen
Suggests:       gstreamer1-plugin-openh264

%description
Native Qt Quick client with chat, direct Mumble, Matty Plugin integration,
Bigscreen remote navigation and an offline editor for Qubes templates.

%prep
%setup -q

%build

%install
PREFIX=%{_prefix} DESTDIR=%{buildroot} ./install.sh

%files
%doc README.md docs
%{_bindir}/matty-plasma
%{_datadir}/matty-plasma
%{_datadir}/applications/ceo.villa.MattyPlasma.desktop
%{_datadir}/icons/hicolor/*x*/apps/ceo.villa.MattyPlasma.png
%{_datadir}/icons/hicolor/scalable/apps/ceo.villa.MattyPlasma.svg
%{_datadir}/metainfo/ceo.villa.MattyPlasma.metainfo.xml
%{_datadir}/knotifications6/matty-plasma.notifyrc
