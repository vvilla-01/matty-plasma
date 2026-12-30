"""Device labels as shown by Matty Android for the same Mattermost sessions."""

import unittest

from matty.extra_admin import session_row, short_date


class SessionLabels(unittest.TestCase):
    def test_device_names(self):
        for props, expected in (
            # As Mattermost 12.2.1 notes them.
            (dict(platform="Android", os="Android", browser="Desktop App/Matty"), "Android · Matty"),
            (dict(platform="Linux", os="Linux", browser="Desktop App/Matty"), "Linux · Matty"),
            (dict(platform="Windows", os="Windows 10", browser="Chrome/141.0"), "Windows 10 · Chrome"),
            (dict(os="Android", browser="Chrome/131.0"), "Android · Chrome"),
            (dict(os="Android", browser="Mobile App/2.32.0+637"), "Android · Mobile App"),
            (dict(os="Linux", browser="Desktop App/5.13.0"), "Linux · Desktop App"),
            (dict(os="Linux", browser="Chrome/131.0"), "Linux · Chrome"),
            # Signed in with Matty Android up to 0.1.45 or Matty Plasma up to 0.43.0.
            (dict(platform="Android", os="Android", browser="Desktop App/0.0"), "Android · Matty"),
            (dict(os=" Android ", browser=" Desktop App /0.0"), "Android · Matty"),
            (dict(platform="Linux", os="Linux", browser="Unknown/0.0"), "Linux · Matty"),
            # Another browser that Mattermost does not know has a version.
            (dict(os="Linux", browser="Unknown/18.0"), "Linux"),
            (dict(os="Windows", browser=" Unknown "), "Windows"),
            (dict(platform="Android", os="Unknown", browser="Desktop App/0.0"), "Desktop App"),
            (dict(os="Unknown", browser="Unknown"), "Unknown device"),
            (dict(os=None, browser={"token": "secret"}), "Unknown device"),
            ({}, "Unknown device"),
            (None, "Unknown device"),
            (["Android"], "Unknown device"),
        ):
            with self.subTest(props=props):
                row = session_row({"id": "s1", "props": props})
                self.assertEqual(row["device"], expected)
                self.assertFalse(row["pat"])

    def test_a_phone_is_told_from_a_computer(self):
        for os, phone in (
            ("Android", True),
            ("iOS", True),
            ("Linux", False),
            ("Windows 10", False),
            (None, False),
        ):
            with self.subTest(os=os):
                self.assertEqual(session_row({"id": "s1", "props": {"os": os}})["phone"], phone)

    def test_token_priority_and_private_fields(self):
        session = dict(
            id="s1",
            token="private",
            device_id="also private",
            create_at=100000,
            last_activity_at=200000,
            props=dict(type="UserAccessToken", os="Android", browser="Desktop App/0.0", csrf="secret"),
        )
        self.assertEqual(
            session_row(session),
            dict(
                id="s1",
                device="Personal access token",
                pat=True,
                phone=False,
                at=200000,
                used=short_date(200000),
            ),
        )
