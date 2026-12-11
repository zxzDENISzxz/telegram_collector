import unittest
from types import SimpleNamespace

from telethon.tl.types import MessageEntityTextUrl

from collector import IT_KEYWORDS, _as_raw_item, _message_links


class CollectorTests(unittest.TestCase):
    def make_message(self, text: str, **kwargs):
        return SimpleNamespace(
            message=text,
            entities=kwargs.get("entities", []),
            id=kwargs.get("id", 321),
            date=kwargs.get("date", None),
            chat=SimpleNamespace(username="freetasks"),
            views=12,
            forwards=0,
            post_author=None,
            forward=None,
            edit_date=None,
            get_entities_text=lambda cls=None: [],
        )

    def test_it_filter_matches_technical_roles(self):
        self.assertRegex("Ищем backend-разработчика", IT_KEYWORDS)
        self.assertRegex("Вакансия: junior data analyst", IT_KEYWORDS)

    def test_it_filter_skips_unrelated_roles(self):
        self.assertIsNone(_as_raw_item(self.make_message("Менеджер по продажам"), "now"))

    def test_raw_item_uses_shared_contract(self):
        item = _as_raw_item(self.make_message("Вакансия QA engineer"), "now")
        self.assertIsNotNone(item)
        self.assertEqual(item.source, "telegram:freetasks")
        self.assertEqual(item.external_id, "321")
        self.assertEqual(item.url, "https://t.me/freetasks/321")
        self.assertEqual(item.payload["text"], "Вакансия QA engineer")

    def test_hidden_telegram_links_are_preserved(self):
        message = self.make_message(
            "Откликнуться",
            entities=[MessageEntityTextUrl(offset=0, length=12, url="https://jobs.example/1")],
        )
        self.assertEqual(_message_links(message), ["https://jobs.example/1"])


if __name__ == "__main__":
    unittest.main()
