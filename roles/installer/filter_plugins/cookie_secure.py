"""Decides whether the instance is clearly reached over https (value `auto` of session_cookie_secure and csrf_cookie_secure).

The decision only uses what the AWX resource says. TLS that ends in front of the ingress (an external load balancer, a
controller that is set up with annotations) cannot be seen from it; then the answer is "not clear" and the cookies stay
without the Secure flag, as before.
"""
from __future__ import absolute_import, division, print_function
__metaclass__ = type

import re

# an annotation that turns the redirect from http to https off (ingress-nginx, F5 NGINX ingress and others use this name)
_REDIRECT_OFF = re.compile(r'ssl-redirect["\']?\s*:\s*["\']?(false|no|off|0)\b', re.IGNORECASE)


def _text(value):
    return '' if value is None else str(value).strip()


def _ingress(args):
    hosts = args.get('ingress_hosts')
    if isinstance(hosts, (list, tuple)) and hosts:
        # one host without a TLS secret is reached over http
        plain = [h for h in hosts if not (isinstance(h, dict) and _text(h.get('tls_secret')))]
        if plain:
            return False, 'the ingress has a host without a TLS secret'
    elif not (_text(args.get('ingress_tls_secret')) and _text(args.get('hostname'))):
        return False, 'the ingress has no TLS secret and hostname in the resource (TLS that ends before the ingress cannot be seen)'
    if _REDIRECT_OFF.search(_text(args.get('ingress_annotations'))):
        return False, 'an annotation of the ingress turns the redirect to https off'
    return True, 'the ingress has a TLS secret for every host'


def cookie_https_access(args):
    """args: ingress_type, ingress_hosts, hostname, ingress_tls_secret, ingress_annotations, service_type, loadbalancer_protocol.

    Returns {'https': bool, 'reason': str}. https is true when the resource sets up at least one way in and every
    way in that it sets up uses https."""
    ways = []
    ingress_type = _text(args.get('ingress_type')).lower()
    service_type = _text(args.get('service_type')).lower()
    if ingress_type == 'route':
        # a route always has TLS (edge, reencrypt or passthrough) and sends http to https
        ways.append((True, 'the route uses TLS'))
    elif ingress_type == 'ingress':
        ways.append(_ingress(args))
    if service_type == 'loadbalancer':
        if _text(args.get('loadbalancer_protocol')).lower() == 'https':
            ways.append((True, 'the load balancer service only has an https port'))
        else:
            ways.append((False, 'the load balancer service uses http'))
    elif service_type == 'nodeport':
        ways.append((False, 'the node port service uses http'))
    if not ways:
        return {'https': False, 'reason': 'the resource does not set up a way in (use an ingress or route in the resource, or set the cookies by hand)'}
    for https, reason in ways:
        if not https:
            return {'https': False, 'reason': reason}
    return {'https': True, 'reason': '; '.join(reason for _, reason in ways)}


class FilterModule(object):
    def filters(self):
        return {'cookie_https_access': cookie_https_access}
