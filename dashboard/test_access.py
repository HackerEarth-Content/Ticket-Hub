import pytest
from fastapi import HTTPException

from core.access import ROLES
from dashboard import access


def test_clean_email_normalises_and_rejects():
    assert (
        access.clean_email("  Sreejith@HackerEarth.com ") == "sreejith@hackerearth.com"
    )
    for bad in ["", "nope", "a@b", "a b@c.com"]:
        with pytest.raises(HTTPException) as e:
            access.clean_email(bad)
        assert e.value.status_code == 422


def test_roles_are_the_three_expected():
    assert set(ROLES) == {"super_admin", "support", "infosec"}


class _Session:
    def __init__(self, member):
        self.member = member

    async def get(self, *_):
        return self.member


@pytest.mark.asyncio
async def test_you_cannot_change_or_remove_yourself():
    s = _Session(type("M", (), {"role": "super_admin"})())
    for call in (
        lambda: access.set_role(s, "me@x.com", "support", "Me@x.com"),
        lambda: access.remove_member(s, "me@x.com", "me@x.com"),
    ):
        with pytest.raises(HTTPException) as e:
            await call()
        assert e.value.status_code == 409


@pytest.mark.asyncio
async def test_missing_member_is_404():
    with pytest.raises(HTTPException) as e:
        await access.remove_member(_Session(None), "gone@x.com", "me@x.com")
    assert e.value.status_code == 404


def test_users_cannot_edit_their_own_email_or_password():
    from models.users import UserUpdate  # noqa: PLC0415

    assert UserUpdate(name="New Name").name == "New Name"
    for bad in ({"email": "sai.revanth@hackerearth.com"}, {"password": "x" * 12}):
        with pytest.raises(Exception, match="can't be changed"):
            UserUpdate(**bad)
