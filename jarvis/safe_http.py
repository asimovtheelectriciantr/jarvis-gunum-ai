"""Tanımlı hizmetlerin URL yönlendirmeleri başka bir hedefe bilgi taşıyamaz."""
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_open(req, *, timeout):
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(
        req, timeout=timeout)
