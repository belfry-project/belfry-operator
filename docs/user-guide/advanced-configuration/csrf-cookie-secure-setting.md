# CSRF Cookie Secure Setting

With `csrf_cookie_secure`, you can pass the value for `CSRF_COOKIE_SECURE` to `/etc/tower/settings.py`

| Name               | Description        | Default |
| ------------------ | ------------------ | ------- |
| csrf_cookie_secure | CSRF Cookie Secure | `auto`  |

`auto` (the default) sets the flag when the resource shows that the instance is only reached over https; `true` and `false` always win. The rules, the table of cases and the notes for an upgrade are on the page of the [session cookie setting](session-cookie-secure-setting.md); they are the same for both settings, which are decided separately.

Example configuration of the `csrf_cookie_secure` setting:

```yaml
spec:
  csrf_cookie_secure: 'false'
```
