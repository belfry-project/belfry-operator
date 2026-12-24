# External login (LDAP, OIDC, SAML)

Belfry currently supports only local username and password login.

Belfry has no LDAP login, so the operator settings that were used to configure it (`extra_settings` with `AUTH_LDAP_*` settings, `ldap_cacert_secret`, `ldap_password_secret`) have no effect on a login. Do not use them.

External login with OIDC and SAML is being brought back. When it is available, you configure it in Belfry itself (not in the AWX resource of the operator), and this page will link to the instructions.

For the admin account, see [Admin user account configuration](admin-user-account-configuration.md).
