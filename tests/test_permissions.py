"""Yetki politikası ve onay akışı testleri (kritik güvenlik davranışları)."""
import time

import pytest

from jarvis.permissions import (AutomationGrant, ConfirmationBroker, PermissionPolicy, Risk)


def test_document_origin_can_never_run_tools():
    p = PermissionPolicy()
    for risk in Risk:
        d = p.evaluate("x", risk, None, "document")
        assert not d.allowed


def test_read_and_reversible_auto_approved_within_scope():
    p = PermissionPolicy(auto_approve_max_risk=1)
    assert p.evaluate("x", Risk.READ, None, "model") .allowed
    d = p.evaluate("x", Risk.REVERSIBLE, None, "model")
    assert d.allowed and not d.needs_confirmation


def test_scope_zero_requires_confirmation_for_reversible():
    p = PermissionPolicy(auto_approve_max_risk=0)
    d = p.evaluate("x", Risk.REVERSIBLE, None, "model")
    assert d.allowed and d.needs_confirmation


def test_sensitive_needs_confirmation_unless_narrow_grant_matches():
    p = PermissionPolicy()
    d = p.evaluate("sms_gonder", Risk.SENSITIVE, None, "model", {"numara": "+12025550104"})
    assert d.needs_confirmation
    p.grants.append(AutomationGrant("sms_gonder", {"numara": "+12025550104"}))
    d = p.evaluate("sms_gonder", Risk.SENSITIVE, None, "model", {"numara": "+12025550104"})
    assert d.allowed and not d.needs_confirmation
    # başka numara -> yetki kapsamı dışında
    d = p.evaluate("sms_gonder", Risk.SENSITIVE, None, "model", {"numara": "+12025550105"})
    assert d.needs_confirmation


def test_expired_grant_does_not_apply():
    p = PermissionPolicy()
    p.grants.append(AutomationGrant("sms_gonder", {}, expires_at=time.time() - 1))
    assert p.evaluate("sms_gonder", Risk.SENSITIVE, None, "model").needs_confirmation


def test_critical_always_needs_confirmation_even_with_grant():
    p = PermissionPolicy()
    p.grants.append(AutomationGrant("veri_sil", {}))
    d = p.evaluate("veri_sil", Risk.CRITICAL, None, "user")
    assert d.allowed and d.needs_confirmation


def test_auto_approve_above_reversible_is_rejected():
    with pytest.raises(ValueError):
        PermissionPolicy(auto_approve_max_risk=2)


def test_disabled_capability_blocks_tool():
    p = PermissionPolicy()
    p.set_capability("camera", False)
    assert not p.evaluate("kamera_oku", Risk.READ, "camera", "user").allowed
    p.set_capability("camera", True)
    assert p.evaluate("kamera_oku", Risk.READ, "camera", "user").allowed


def test_remote_origin_limited_to_read():
    p = PermissionPolicy()
    assert p.evaluate("x", Risk.READ, None, "remote").allowed
    assert not p.evaluate("x", Risk.REVERSIBLE, None, "remote").allowed
    assert not p.evaluate("x", Risk.CRITICAL, None, "remote").allowed


def test_unknown_origin_rejected():
    assert not PermissionPolicy().evaluate("x", Risk.READ, None, "web").allowed


def test_confirmation_is_single_use():
    b = ConfirmationBroker(ttl_seconds=60)
    pa = b.create("veri_sil", {"kapsam": "all"}, "sil", Risk.CRITICAL)
    assert b.take(pa.id) is not None
    assert b.take(pa.id) is None


def test_confirmation_expires():
    b = ConfirmationBroker(ttl_seconds=0.01)
    pa = b.create("veri_sil", {"kapsam": "all"}, "sil", Risk.CRITICAL)
    time.sleep(0.03)
    assert b.take(pa.id) is None


def test_confirmation_unknown_id():
    assert ConfirmationBroker().take("uydurma") is None


def test_confirmation_args_are_copied():
    b = ConfirmationBroker()
    args = {"kapsam": "history"}
    pa = b.create("veri_sil", args, "sil", Risk.CRITICAL)
    args["kapsam"] = "all"  # sonradan değiştirme onaylanan işlemi değiştirmemeli
    assert b.take(pa.id).args == {"kapsam": "history"}
