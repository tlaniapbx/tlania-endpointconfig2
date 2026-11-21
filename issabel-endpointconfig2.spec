%define modname endpointconfig2

Summary: Issabel Endpoint Configurator Module
Name: issabel-endpointconfig2
Version: 5.0.0
Release: 17.1
License: GPL-2.0-only
Group:   Applications/System
Source0: issabel-%{modname}-%{version}.tar.gz
BuildArch: noarch
BuildRequires: systemd-rpm-macros
BuildRequires: unzip

# %%pre: rpm -q; %%post: issabel-menumerge, issabel-dbprocess, systemctl
Requires(pre): coreutils
Requires(pre): rpm
Requires(post): issabel-framework >= 5.0.0-14
Requires(post): systemd
Requires(preun): issabel-framework >= 5.0.0-14
Requires(postun): systemd
# paloDB sobre PDO, framework PHP 8.5, Smarty 5
Requires: issabel-framework >= 5.0.0-14
# phonesrv sirve la libreta de direcciones mediante las bibliotecas de agenda
Requires: issabel-agenda >= 5.0.0-5
# el motor lee /etc/amportal.conf y la base de datos asterisk (extensiones)
Requires: issabelPBX >= 2.12.0
# esquema endpointconfig en MariaDB (PDO MySQL), descargas SimpleXML/XMLWriter
Requires: php-pdo
Requires: php-mysqlnd
Requires: php-xml
# Escaneo de red (detect_endpoints)
Requires: nmap
# Los teléfonos descargan su configuración por TFTP (tftp.socket, drop-in)
Requires: tftp-server
# Motor de configuración (issabel-endpointconfig) y clases de fabricantes
Requires: python3
Requires: python3-daemon
Requires: python3-mysqlclient
Requires: python3-paramiko
Requires: python3-tempita
# Feed RSS en las pantallas de los teléfonos; se degrada con un aviso si falta
Recommends: php-simplepie
# semanage: contexto de archivo SELinux de /tftpboot
Recommends: policycoreutils-python-utils

%description
The Issabel Endpoint Configurator is a complete rewrite and reimplementation of
the elastix-pbx module known as the Endpoint Configurator. This rewrite
addresses several known design flaws in the old Endpoint Configurator and should
eventually be integrated as the new standard configurator in issabel-pbx.

User-visible features:
- Supports assignment of multiple accounts to a single endpoint.
- Automatic model detection implemented for most supported manufacturers.
- Improved user interface written with Ember.js.
- Network parameters can be updated onscreen in addition to being uploaded.
- Endpoint network scan is cancellable.
- The configuration of every endpoint is executed in parallel, considerably
  shortening the potential wait until all endpoints are configured.
- A log of the actual endpoint configuration can be displayed for diagnostics.
- Supports two additional download formats in addition to the download format of
  the old endpoint configurator - required for multiple account support.
- Custom properties can be assigned to the endpoint and per account, until GUI
  support is properly added.
- For supported phones, the module provides an HTTP resource to serve remote
  services, such as a phonebook browser, for better integration with Issabel.

For developers:
- The architecture of the module is plugin-friendly. Each vendor implementation
  (written in Python) has been completely encapsulated and no vendor-specific
  logic remains in the module core itself. To add a new vendor, it is enough to
  write a new implementation class in Python, add new templates if necessary,
  and add database records for MACs. Patching of the core is no longer required.
- Foundation for replacing the standard configurator dialog with a
  vendor-specific one (not yet used).

%prep
%setup -n %{name}-%{version}

%install
rm -rf %{buildroot}

# Módulo web
mkdir -p %{buildroot}/var/www/html/modules/
mv modules/endpoint_configurator %{buildroot}/var/www/html/modules/

# Apache: puntos de entrada de servicios de teléfonos (HTTP, sin redirección a HTTPS)
install -D -m 0644 setup/etc/httpd/conf.d/issabel-endpointconfig.conf \
    %{buildroot}/etc/httpd/conf.d/issabel-endpointconfig.conf

# drop-in de tftp.service: sirve /tftpboot (los drop-ins del paquete van en %%{_unitdir})
install -D -m 0644 setup/etc/systemd/tftp.service.d/issabel-endpointconfig.conf \
    %{buildroot}%{_unitdir}/tftp.service.d/issabel-endpointconfig.conf

# Motor de configuración, escaneo de red privilegiado y clases de fabricantes
install -D -m 0755 setup/usr/bin/issabel-endpointconfig \
    %{buildroot}/usr/bin/issabel-endpointconfig
install -D -m 0755 setup/usr/share/issabel/privileged/detect_endpoints \
    %{buildroot}/usr/share/issabel/privileged/detect_endpoints
mkdir -p %{buildroot}/usr/share/issabel/
mv setup/usr/share/issabel/endpoint-classes %{buildroot}/usr/share/issabel/
find %{buildroot}/usr/share/issabel/endpoint-classes -name __pycache__ -prune -exec rm -rf {} +

# Plantillas específicas del sitio (BaseEndpoint ENDPOINT_CUSTOM_DIR)
mkdir -p %{buildroot}/usr/local/share/issabel/endpoint-classes/tpl

# Archivos servidos a los teléfonos por TFTP
mkdir -p %{buildroot}/tftpboot
unzip -q setup/tftpboot/P0S3-08-8-00.zip -d %{buildroot}/tftpboot/
rm setup/tftpboot/P0S3-08-8-00.zip
mv setup/tftpboot/* %{buildroot}/tftpboot/

# Datos que necesita el scriptlet %%post (menu.xml, setup/db)
mkdir -p    %{buildroot}/usr/share/issabel/module_installer/%{name}-%{version}-%{release}/setup/
mv setup/db %{buildroot}/usr/share/issabel/module_installer/%{name}-%{version}-%{release}/setup/
mv menu.xml %{buildroot}/usr/share/issabel/module_installer/%{name}-%{version}-%{release}/

# Las plantillas, datos y módulos Python no son ejecutables (una plantilla Yealink que
# empiece con "#!version:" haría que brp-mangle-shebangs se detuviera)
find %{buildroot}/usr/share/issabel/endpoint-classes %{buildroot}/tftpboot \
    %{buildroot}/usr/share/issabel/module_installer -type f -exec chmod 0644 {} +

%pre
mkdir -p /usr/share/issabel/module_installer/%{name}-%{version}-%{release}/
touch /usr/share/issabel/module_installer/%{name}-%{version}-%{release}/preversion_%{modname}.info
if [ $1 -eq 2 ]; then
    rpm -q --queryformat='%%{VERSION}-%%{RELEASE}' %{name} > /usr/share/issabel/module_installer/%{name}-%{version}-%{release}/preversion_%{modname}.info
fi

%post
pathModule="/usr/share/issabel/module_installer/%{name}-%{version}-%{release}"
preversion=$(cat "$pathModule/preversion_%{modname}.info" 2>/dev/null)
rm -f "$pathModule/preversion_%{modname}.info"

# Agregar el módulo a los menús de Issabel.
issabel-menumerge "$pathModule/menu.xml"

# Las builds antiguas registraban el módulo con el id de menú "endpointconfig2";
# eliminar un id que no existe no hace nada.
issabel-menuremove "endpointconfig2"

# esquema endpointconfig en MariaDB (encolado para firstboot cuando está detenida)
if [ $1 -eq 1 ]; then #install
    issabel-dbprocess "install" "$pathModule/setup/db"
elif [ $1 -eq 2 ]; then #update
    issabel-dbprocess "update" "$pathModule/setup/db" "$preversion"
fi

# El reinicio de teléfonos usa AMI PJSIPNotify: res_pjsip_notify no carga sin
# pjsip_notify.conf (basta un archivo vacío; los eventos se envían en línea)
if [ -d /etc/asterisk ] && [ ! -e /etc/asterisk/pjsip_notify.conf ]; then
    install -m 0640 -o asterisk -g asterisk /dev/null /etc/asterisk/pjsip_notify.conf 2>/dev/null || :
    if [ -d /run/systemd/system ] && systemctl -q is-active asterisk 2>/dev/null; then
        asterisk -rx 'module load res_pjsip_notify.so' >/dev/null 2>&1 || :
    fi
fi

# SELinux: in.tftpd lee y el configurador escribe en /tftpboot
if command -v selinuxenabled >/dev/null 2>&1 && selinuxenabled && command -v semanage >/dev/null 2>&1; then
    semanage fcontext -a -t tftpdir_rw_t '/tftpboot(/.*)?' >/dev/null 2>&1 \
        || semanage fcontext -m -t tftpdir_rw_t '/tftpboot(/.*)?' >/dev/null 2>&1 || :
    restorecon -R /tftpboot >/dev/null 2>&1 || :
fi

# TFTP mediante tftp.socket (tftp-server) con el drop-in de /tftpboot. Sin un
# systemd en ejecución (build de imagen, chroot) solo se habilita la unidad.
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload >/dev/null 2>&1 || :
    systemctl enable --now tftp.socket >/dev/null 2>&1 || :
    systemctl try-restart tftp.service >/dev/null 2>&1 || :
    # Cargar issabel-endpointconfig.conf (phonesrv sin redirección a HTTPS)
    systemctl try-reload-or-restart httpd.service >/dev/null 2>&1 || :
else
    systemctl enable tftp.socket >/dev/null 2>&1 || :
fi

%clean
rm -rf %{buildroot}

%preun
# Tlania bridge (T7.2): skip the uninstall actions while tlania-migrate-from-issabel --prepare
# marks the move to the tlania-* package that obsoletes this one (it keeps this state)
[ -e /var/lib/tlania/migrating ] && exit 0
pathModule="/usr/share/issabel/module_installer/%{name}-%{version}-%{release}"
if [ $1 -eq 0 ] ; then # Validation for desinstall this rpm
  echo "Delete endpoint configurator menus"
  issabel-menuremove "endpoint_configurator"

  echo "Dump and delete %{name} databases"
  issabel-dbprocess "delete" "$pathModule/setup/db"
fi

%postun
# Tlania bridge (T7.2): skip the uninstall actions while tlania-migrate-from-issabel --prepare
# marks the move to the tlania-* package that obsoletes this one (it keeps this state)
[ -e /var/lib/tlania/migrating ] && exit 0
if [ $1 -eq 0 ] ; then # erase
    if command -v selinuxenabled >/dev/null 2>&1 && selinuxenabled && command -v semanage >/dev/null 2>&1; then
        semanage fcontext -d '/tftpboot(/.*)?' >/dev/null 2>&1 || :
    fi
    if [ -d /run/systemd/system ]; then
        systemctl daemon-reload >/dev/null 2>&1 || :
        systemctl try-restart tftp.service >/dev/null 2>&1 || :
        systemctl try-reload-or-restart httpd.service >/dev/null 2>&1 || :
    fi
fi

%files
%defattr(-, root, root, -)
/var/www/html/modules/endpoint_configurator
%config(noreplace) %attr(0644, root, root) /etc/httpd/conf.d/issabel-endpointconfig.conf
%dir %{_unitdir}/tftp.service.d
%attr(0644, root, root) %{_unitdir}/tftp.service.d/issabel-endpointconfig.conf
%attr(0755, root, root) /usr/bin/issabel-endpointconfig
%attr(0755, root, root) /usr/share/issabel/privileged/detect_endpoints
/usr/share/issabel/endpoint-classes
%dir /usr/local/share/issabel
%dir /usr/local/share/issabel/endpoint-classes
%dir /usr/local/share/issabel/endpoint-classes/tpl
# El configurador (usuario asterisk) escribe los archivos de teléfono; nunca escribible por todos
%dir %attr(0775, root, asterisk) /tftpboot
%defattr(0644, root, root, 0755)
/tftpboot/*
%defattr(-, root, root, -)
/usr/share/issabel/module_installer/%{name}-%{version}-%{release}

%changelog
* Sat Nov 21 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-17.1
- Bridge release before the move to Tlania 0.1.0 alpha: while
  /var/lib/tlania/migrating exists (tlania-migrate-from-issabel --prepare)
  %%preun keeps the endpoint configurator menus, %%postun the /tftpboot SELinux file context
  when the tlania-* package obsoletes this one. A plain erase still cleans up.

* Sat Nov 21 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-17
- Phone services (RSS feeds menu of Polycom, Aastra and Cisco phones) no longer
  offer the Issabel News and Issabel Training feeds (www.issabel.org,
  www.issabel.com). Provisioning files are unchanged.
- License tag in SPDX form (GPL-2.0-only), matching the license texts and source headers (license text file added).

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-16
- Event streams release the PHP session lock while waiting for events (the
  user's other requests blocked for up to two minutes).

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-15
- Event streams use their own token in the URL (HMAC of the session token,
  read-only); the write token is no longer accepted in the query string.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-14
- index.php: the helper added in 5.0.0-12 was after the closing PHP tag and
  was sent as text before every answer of the module.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-13
- Grandstream: clear the failover SIP server of every configured account; a
  phone moved from another PBX kept registering it and fail2ban banned it.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-12
- A finished endpoint configuration no longer stays "in progress" in the
  session when the page did not follow its progress; its log is kept.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-11
- Grandstream JSON interface: send a same-site Referer; current GXP16xx
  firmware refused the login with HTTP 403.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-10
- %post reads the previous version written by %pre without a newline: it
  was lost and database updates were skipped on every RPM upgrade.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-9
- A finished network scan no longer stays "in progress" in the session when
  the page did not follow its progress; cancelling clears it too.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-8
- Network scan detects current Grandstream phones (MAC prefixes C0:74:AD,
  EC:74:D7) and knows the GXP1610/1615/1620/1628/1630 models.

* Thu Nov 19 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-7
- Endpoint configuration fails with a clear message when no selected
  endpoint has an IP address from a network scan (it reported success
  doing nothing).

* Wed Nov 18 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-6
- phonesrv/contacts.php checks the EXTENSION:PASSWORD token with
  paloACL::checkPassword() (plaintext against the salted password_hash);
  the MD5 of the password is no longer a credential.
- Requires issabel-framework >= 5.0.0-14 (paloACL::checkPassword).

* Wed Nov 18 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-5
- jQuery 3: endpoint_configurator: Ember 1.5.1 guarded so it boots on jQuery
  3 (fixHooks), JQ.ButtonSet uses controlgroup/checkboxradio, JSON.parse,
  liteUploader uses .on().
- Requires issabel-framework >= 5.0.0-11 (jQuery 3.7.1, jQuery UI 1.14.2).

* Wed Nov 18 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-4
- AMI headers with a NUL byte are refused (as CR/LF already were).
- phonesrv/contacts.php serves an extension's directory only when the
  authenticated user owns that extension (acl_user.extension).
- Requires issabelPBX (the engine reads /etc/amportal.conf and the
  asterisk database).

* Mon Nov 16 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-3
- Generated phone configs 0644 (python-daemon umask 0 left them world-writable
  and rewritable over TFTP); data files installed 0644 (brp-mangle-shebangs).
- Model change keeps PJSIP accounts (they count against max_sip_accounts).
- Empty pjsip_notify.conf so res_pjsip_notify loads for PJSIPNotify.
- Missing pjsipsettings/iaxsettings tables fall back to the default port.

* Mon Nov 16 2026 Evert Daniel Romero Garrido <taniapbx@gmail.com> - 5.0.0-2
- Port to AlmaLinux 10, PHP 8.5 and Asterisk 24: only EL10/EPEL 10
  dependencies (no python-cjson, py-Asterisk, python3-eventlet,
  python3-pyOpenSSL nor xinetd), php-simplepie only recommended, no
  rhel conditionals nor shebang patch, escaped rpm query tags.
- TFTP through tftp.socket with a tftp.service drop-in serving /tftpboot;
  /tftpboot is 0775 root:asterisk (no chmod 777) with the tftpdir_rw_t
  SELinux context; httpd reloaded instead of service httpd restart.
- Apache: only phonesrv.php and contacts.php are HTTP entry points.
- Digium DPMA data no longer installed (no res_digium_phone, PJSIP only);
  GRANT to the existing asteriskuser account only.
- %files owns only this package's files; obsolete elastix
  Conflicts/Obsoletes removed.
