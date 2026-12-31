import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slack_tasks as s  # noqa: E402

USERS = {"U1": {"name": "Falis Ahmed", "email": "falis@x.com"}, "U2": {"name": "Terry", "email": ""}}
COLS = {"Person": "person", "Status": "status", "Deadline": "date_mm7ytd1z", "Notes/Updates": "text_mm7xv1hm"}


def task(**kw):
    base = {"title": "Fix sink", "details": "Kitchen sink leaks.", "assignee_ids": [11], "country": "Canada",
            "deadline": "", "source": "slack", "source_conversation": "C1", "source_message": "1760000000.000100"}
    base.update(kw)
    return base


class ReadableTests(unittest.TestCase):
    def test_mentions_channels_and_links(self):
        text = "<@U1> please check <#C9|maintenance> <https://a.com|form> <https://b.com> <!here>"
        self.assertEqual(s.readable(text, USERS),
                         "@Falis Ahmed please check #maintenance form (https://a.com) https://b.com @here")

    def test_unknown_user_keeps_id(self):
        self.assertEqual(s.readable("<@U404> hi", USERS), "@U404 hi")


class FilterTests(unittest.TestCase):
    def test_skips_joins_and_empty(self):
        self.assertFalse(s.is_conversation({"subtype": "channel_join", "text": "joined"}))
        self.assertFalse(s.is_conversation({"text": ""}))
        self.assertTrue(s.is_conversation({"text": "Can someone restock towels?"}))
        self.assertTrue(s.is_conversation({"subtype": "file_share", "text": "", "files": [{"name": "a.jpg"}]}))


class TranscriptTests(unittest.TestCase):
    def fake_paged(self, method, key, **params):
        if method == "conversations.history":
            return iter([
                {"ts": "100.0", "user": "U1", "text": "old message"},
                {"ts": "150.0", "user": "U1", "text": "thread parent", "reply_count": 1, "latest_reply": "250.0"},
                {"ts": "300.0", "user": "U2", "text": "new message"},
            ])
        return iter([{"ts": "150.0", "text": "thread parent"}, {"ts": "250.0", "user": "U2", "text": "on it"}])

    def test_marks_new_messages_and_new_replies(self):
        with mock.patch.object(s, "slack_paged", side_effect=self.fake_paged):
            lines, count = s.channel_transcript({"id": "C1"}, USERS, checkpoint=200.0, now=400.0)
        self.assertEqual(count, 2)
        self.assertTrue(lines[0].startswith("[context] id=100.0"))
        self.assertTrue(lines[1].startswith("[context] id=150.0"))
        self.assertIn("reply [NEW] id=250.0", lines[2])
        self.assertTrue(lines[3].startswith("[NEW] id=300.0"))


class GuestTranscriptTests(unittest.TestCase):
    res = {"id": "R1", "code": "HM1", "platform": "airbnb", "check_in": "2026-10-10T16:00:00-04:00",
           "check_out": "2026-10-20T10:00:00-04:00", "guest": {"first_name": "Brent", "last_name": "McKenzie"},
           "properties": [{"id": "P1"}]}
    messages = {"data": [  # Hospitable returns newest first
        {"id": 4, "created_at": "2026-10-15T12:13:21Z", "sender_type": "host", "source": "public_api",
         "author": None, "sender": {"full_name": "Mohamed A"}, "body": "Thanks, it's all set."},
        {"id": 3, "created_at": "2026-10-15T12:10:15Z", "sender_type": "guest", "source": "platform",
         "body": "The dishwasher\nis leaking.", "attachments": [{"url": "x"}]},
        {"id": 2, "created_at": "2026-10-14T09:00:00Z", "sender_type": "host", "source": "automated",
         "body": "Check-in reminder"},
        {"id": 1, "created_at": "2026-10-14T00:18:44Z", "sender_type": "host", "source": "AI",
         "author": {"name": "Ivy Monteagudo"}, "body": "Rescheduled for Thursday."},
    ]}

    def test_transcript(self):
        checkpoint = s.iso_ts("2026-10-15T12:00:00Z")
        with mock.patch.object(s, "hospitable", return_value=self.messages):
            lines, count = s.guest_transcript(self.res, {}, checkpoint, now=checkpoint + 3600)
        self.assertEqual(count, 2)
        self.assertEqual(len(lines), 3)  # automated reminder dropped
        self.assertIn("[context] id=1", lines[0])
        self.assertIn("Ivy Monteagudo (host): Rescheduled", lines[0])
        self.assertIn("[NEW] id=3", lines[1])
        self.assertIn("Brent McKenzie (guest): The dishwasher is leaking. [1 attachment(s)]", lines[1])
        self.assertIn("Mohamed A (host)", lines[2])

    def test_holding_replies_are_not_new(self):
        msgs = {"data": [
            {"id": 6, "created_at": "2026-10-15T12:20:00Z", "sender_type": "host", "source": "public_api",
             "body": "Thanks for asking. I've received your message and will get back to you.\u200b\u200c\u200d"},
            {"id": 5, "created_at": "2026-10-15T12:15:00Z", "sender_type": "host", "source": "public_api",
             "body": "Sorry for the trouble with this. Let me take a look and I'll get back to you soon."},
        ]}
        checkpoint = s.iso_ts("2026-10-15T12:00:00Z")
        with mock.patch.object(s, "hospitable", return_value=msgs):
            lines, count = s.guest_transcript(self.res, {}, checkpoint, now=checkpoint + 3600)
        self.assertEqual(count, 0)  # nothing to send to Claude
        self.assertTrue(all(l.startswith("[context]") for l in lines))

    def test_holding_reply_patterns(self):
        for text in ("Thank you.", "You're very welcome, Brent!", "Hi Brent! Thanks for reaching out. I'll get back to you shortly.",
                     "Thanks for trying that. Let me look into this for you and I'll get back to you shortly."):
            self.assertTrue(s.is_holding_reply(text), text)
        for text in ("Thanks, it's all set.", "Thanks for sending that over.", "Glad it all worked out.",
                     "Thanks for letting me know. I'll communicate directly with the guests through the app going forward.",
                     "Thanks for checking! The dates from 11/30 through 12/31 are open.",
                     "I'm looking into the Wi-Fi issue for you now. I'll get back to you shortly.",
                     "I understand the request, but I'm not able to make an exception here. I'll get back to you shortly.", ""):
            self.assertFalse(s.is_holding_reply(text), text)

    def test_property_and_header(self):
        props = {"P1": {"name": "600 Sarnia Rd", "country": "Canada"}}
        prop = s.reservation_property(self.res, props)
        self.assertEqual(prop["country"], "Canada")
        header = s.guest_header(self.res, prop)
        self.assertIn("source hospitable, conversation id R1", header)
        self.assertIn("Brent McKenzie at 600 Sarnia Rd (Canada)", header)
        self.assertEqual(s.reservation_property({"properties": []}, props)["country"], "Unknown")


class QuoTests(unittest.TestCase):
    line = {"id": "PN1", "number": "+15195550100", "name": "Canada", "country": "Canada"}

    def test_parse_numbers(self):
        self.assertEqual(s.parse_quo_numbers("+1 (519) 555-0100=Canada, +16175550100=USA"),
                         {"+15195550100": "Canada", "+16175550100": "USA"})

    def test_lines_mapping_and_name_fallback(self):
        pages = [{"id": "PN1", "number": "+15195550100", "name": "Main"},
                 {"id": "PN2", "number": "+16175550100", "name": "Instastay USA"},
                 {"id": "PN3", "number": "+12125550100", "name": "Other"}]
        with mock.patch.object(s, "quo_pages", return_value=iter(pages)):
            lines = s.quo_lines({"+15195550100": "Canada"})
        self.assertEqual([l["country"] for l in lines], ["Canada", "USA", "Unknown"])

    def test_transcript_marks_new_texts(self):
        checkpoint = s.iso_ts("2026-10-15T12:00:00Z")
        msgs = [{"id": "AC2", "createdAt": "2026-10-15T12:05:00Z", "direction": "incoming",
                 "from": "+15195551234", "text": "The furnace\nis making noise"},
                {"id": "AC1", "createdAt": "2026-10-15T11:00:00Z", "direction": "outgoing", "text": "Hi!"},
                {"id": "AC0", "createdAt": "2026-10-15T10:00:00Z", "direction": "incoming", "text": "  "}]
        with mock.patch.object(s, "quo_pages", return_value=iter(msgs)):
            lines, count = s.quo_transcript(self.line, {"participants": ["+15195551234"]}, checkpoint, checkpoint + 600)
        self.assertEqual(count, 1)
        self.assertEqual(len(lines), 2)
        self.assertIn("[context] id=AC1", lines[0])
        self.assertIn("team: Hi!", lines[0])
        self.assertIn("[NEW] id=AC2", lines[1])
        self.assertIn("+15195551234: The furnace is making noise", lines[1])


class PropertyAndDeadlineTests(unittest.TestCase):
    catalog = {"Canada": [{"id": 501, "name": "600 Sarnia Rd", "address": "", "hospitable_id": "H-SARNIA"},
                          {"id": 502, "name": "1494 Commissioners Rd", "address": "", "hospitable_id": "H-COMM"}],
               "USA": [{"id": 601, "name": "22 Euston", "address": "", "hospitable_id": "H-EUSTON"}]}

    def test_guest_task_uses_reservation_property(self):
        ids = s.task_properties(task(property_ids=[501]), "Canada", self.catalog, "H-COMM")
        self.assertEqual(ids, [502])

    def test_claude_pick_is_checked_against_country(self):
        self.assertEqual(s.task_properties(task(property_ids=[501, 601, 501]), "Canada", self.catalog), [501])
        self.assertEqual(s.task_properties(task(property_ids=[]), "USA", self.catalog), [])

    def test_unknown_hospitable_property_falls_back_to_claude(self):
        self.assertEqual(s.task_properties(task(property_ids=[501]), "Canada", self.catalog, "H-NEW"), [501])

    def test_deadline(self):
        today = s.dt.date(2026, 10, 15)
        self.assertEqual(s.clean_deadline("2026-10-17", today), "2026-10-17")
        self.assertEqual(s.clean_deadline("2026-10-01", today), "2026-10-15")  # never in the past
        self.assertEqual(s.clean_deadline("", today), "2026-10-18")
        self.assertEqual(s.clean_deadline("soon", today), "2026-10-18")

    def test_property_link_value(self):
        cols = {**COLS, "Property Link": "board_relation_x"}
        vals = s.column_values(task(), cols, {11}, "n", [502])
        self.assertEqual(vals["board_relation_x"], {"item_ids": [502]})
        self.assertNotIn("board_relation_x", s.column_values(task(), cols, {11}, "n", []))


class TaskUpdateTests(unittest.TestCase):
    board = {"board_id": 1, "cols": {**COLS}, "done_group_id": "g_done"}

    def run_update(self, action, deadline=""):
        calls = []
        with mock.patch.object(s, "monday", side_effect=lambda q, v=None, **_: calls.append((q, v)) or {}):
            s.apply_task_update(self.board, 42, action, "Ivy sent the parking rules.", deadline)
        return calls

    def test_done_sets_status_moves_and_comments(self):
        calls = self.run_update("done")
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads(calls[0][1]["vals"]), {"status": {"label": "Done"}})
        self.assertIn("move_item_to_group", calls[1][0])
        self.assertEqual(calls[1][1], {"item": 42, "group": "g_done"})
        self.assertIn("create_update", calls[2][0])
        self.assertEqual(calls[2][1]["body"], "Ivy sent the parking rules.")

    def test_in_progress_with_new_deadline(self):
        calls = self.run_update("in_progress", "2026-10-20")
        self.assertEqual(json.loads(calls[0][1]["vals"]),
                         {"status": {"label": "Working on it"}, "date_mm7ytd1z": {"date": "2026-10-20"}})
        self.assertEqual(len(calls), 2)  # no move

    def test_note_only_comments(self):
        calls = self.run_update("note")
        self.assertEqual(len(calls), 1)
        self.assertIn("create_update", calls[0][0])

    def test_load_board_lists_only_open_one_off_tasks(self):
        items = [
            {"id": "1", "name": "Reply to Heather", "group": {"id": s.TASK_GROUP, "title": "Active task"},
             "column_values": [{"id": "status", "text": "Not done"}, {"id": "person", "text": "Anna"},
                               {"id": "link", "text": None, "linked_item_ids": ["900"]},
                               {"id": "date_mm7ytd1z", "text": "2026-10-16"}, {"id": "country", "text": "USA"},
                               {"id": "text_mm7xv1hm", "text": "Ask about parking\n[hospitable R1 55]"}]},
            {"id": "2", "name": "Daily check", "group": {"id": "topics", "title": "Daily Checklist"},
             "column_values": [{"id": "status", "text": ""}, {"id": "text_mm7xv1hm", "text": ""},
                               {"id": "country", "text": "Both"}]},
            {"id": "3", "name": "Old", "group": {"id": s.DONE_GROUP, "title": "Completed task"},
             "column_values": [{"id": "status", "text": "Done"}, {"id": "text_mm7xv1hm", "text": "[slack C1 1.2]"}]},
        ]
        layout = ({"Person": "person", "Status": "status", "Deadline": "date_mm7ytd1z", "Notes/Updates": "text_mm7xv1hm",
                   "Country": "country", "Property Link": "link"},
                  {"Active task": s.TASK_GROUP, "Completed task": s.DONE_GROUP, "Claims": "group_mm8m6aaz"})
        with mock.patch.object(s, "board_layout", return_value=layout), mock.patch.object(s, "board_items", return_value=items):
            board = s.load_board()
        self.assertEqual(list(board["updatable"]), [1])
        t = board["updatable"][1]
        self.assertEqual(t["from"], "hospitable conversation R1")
        self.assertEqual(t["notes"], "Ask about parking")
        self.assertEqual(t["deadline"], "2026-10-16")
        self.assertEqual(t["country"], "USA")
        self.assertEqual(board["open_tasks"], ["- [Both] Daily check (assigned: nobody)"])
        self.assertEqual(board["board_id"], s.HUB["tasks_board"])
        self.assertEqual(len(board["open_tasks"]), 1)  # checklist only; one-off tasks are listed once, as updatable
        self.assertEqual(board["keys"], {("hospitable", "R1", "55"), ("slack", "C1", "1.2")})
        self.assertEqual(board["group_id"], s.TASK_GROUP)
        self.assertEqual(board["done_group_id"], s.DONE_GROUP)
        self.assertEqual(board["order"], {s.TASK_GROUP: [("1", "900")]})  # one-off groups only
        self.assertEqual(board["category_group_ids"], {"Claims": "group_mm8m6aaz"})  # no Property Maintenance group here


class CandidateFilterTests(unittest.TestCase):
    def test_candidate_phones(self):
        cols = {"boards": [{"columns": [{"id": "phone_x", "type": "phone"}, {"id": "name", "type": "name"}]}]}
        items = [{"column_values": [{"id": "phone_x", "text": "+12267009127"}]},
                 {"column_values": [{"id": "phone_x", "text": "(226) 919-6393"}]},
                 {"column_values": [{"id": "phone_x", "text": ""}]}]
        with mock.patch.object(s, "monday", return_value=cols), mock.patch.object(s, "board_items", return_value=items):
            self.assertEqual(s.candidate_phones(5), {"+12267009127", "+12269196393"})
        self.assertEqual(s.candidate_phones(0), set())

    def test_read_quo_skips_candidates(self):
        line = {"id": "PN1", "number": "+12267813731", "name": "London", "country": "Canada"}
        convos = [{"id": "C1", "participants": ["+12267009127"]}, {"id": "C2", "participants": ["+15195550000"]}]
        seen = []
        with mock.patch.object(s, "candidate_phones", return_value={"+12267009127"}), \
             mock.patch.object(s, "quo_lines", return_value=[line]), \
             mock.patch.object(s, "quo_pages", return_value=iter(convos)), \
             mock.patch.object(s, "quo_transcript", side_effect=lambda l, c, cp, n: seen.append(c["id"]) or ([], 0)):
            s.read_quo(0, 1)
        self.assertEqual(seen, ["C2"])


class MondayValueTests(unittest.TestCase):
    def test_column_values(self):
        vals = s.column_values(task(assignee_ids=[11, 11, 99], deadline="2026-10-20"), COLS, {11, 12}, "notes")
        self.assertEqual(vals["person"], {"personsAndTeams": [{"id": 11, "kind": "person"}]})
        self.assertEqual(vals["status"], {"label": "Not done"})
        self.assertEqual(vals["date_mm7ytd1z"], {"date": "2026-10-20"})
        self.assertEqual(vals["text_mm7xv1hm"], "notes")

    def test_country_is_set_on_the_hub(self):
        cols = {**COLS, "Country": "country"}
        self.assertEqual(s.column_values(task(), cols, {11}, "n", country="USA")["country"], {"label": "USA"})
        self.assertNotIn("country", s.column_values(task(), cols, {11}, "n"))

    def test_category_is_set(self):
        cols = {**COLS, "Category": "cat"}
        self.assertEqual(s.column_values(task(category="Guest"), cols, {11}, "n")["cat"], {"label": "Guest"})
        self.assertNotIn("cat", s.column_values(task(category="Other"), cols, {11}, "n"))

    def test_no_person_or_bad_deadline(self):
        vals = s.column_values(task(assignee_ids=[], deadline="Friday"), COLS, {11}, "n")
        self.assertNotIn("person", vals)
        self.assertNotIn("date_mm7ytd1z", vals)

    def test_notes_carry_source_key(self):
        notes = s.build_notes(task(details="x" * 5000), "Slack: https://t.slack.com/archives/C1/p1760000000000100")
        self.assertLessEqual(len(notes), s.NOTES_LIMIT)
        self.assertEqual(s.SOURCE_KEY_RE.findall(notes), [("slack", "C1", "1760000000.000100")])

    def test_hospitable_source_key(self):
        notes = s.build_notes(task(source="hospitable", source_conversation="c83b8b9d-0992-4fa9", source_message="1303734654"),
                              "Hospitable: Brent McKenzie at 600 Sarnia Rd, reservation HMRX95F3M4")
        self.assertEqual(s.SOURCE_KEY_RE.findall(notes), [("hospitable", "c83b8b9d-0992-4fa9", "1303734654")])

    def test_permalink(self):
        self.assertEqual(s.permalink_for("https://insta.slack.com/", "C1", "1760000000.000100"),
                         "https://insta.slack.com/archives/C1/p1760000000000100")


class AssignmentTests(unittest.TestCase):
    USERS = [{"id": 1, "name": "Anna"}, {"id": 2, "name": "Ivy Monteagudo"}, {"id": 3, "name": "Waleed"},
             {"id": 4, "name": "Rommel Delos Santos"}, {"id": 5, "name": "Ian Anthony"},
             {"id": 6, "name": "Alexsies Carmel Castro"}]
    STAFF = s.current_staff(USERS)

    def test_former_staff_are_dropped(self):
        self.assertEqual([u["id"] for u in self.STAFF], [3, 4, 5, 6])

    def test_each_area_goes_to_its_person_whoever_was_asked(self):
        for area, who in (("customer_service", 4), ("maintenance", 5), ("cleaning", 5), ("listings", 5),
                          ("purchases_expenses", 6)):
            for asked in ([], [2], [3], [1, 3]):
                self.assertEqual(s.assign_people(task(area=area, assignee_ids=asked), self.STAFF), [who])

    def test_other_work_goes_to_whoever_was_asked(self):
        self.assertEqual(s.assign_people(task(area="other", assignee_ids=[3, 5, 3]), self.STAFF), [3, 5])
        self.assertEqual(s.assign_people(task(area="other", assignee_ids=[2, 3]), self.STAFF), [3])
        self.assertEqual(s.assign_people(task(area="other", assignee_ids=[1]), self.STAFF), [])

    def test_owner_tasks_nobody_was_asked_to_do(self):
        self.assertEqual(s.assign_people(task(area="other", category="Owners", assignee_ids=[2]), self.STAFF), [4])
        self.assertEqual(s.assign_people(task(area="other", category="Owners", assignee_ids=[3]), self.STAFF), [3])

    def test_missing_area_person_falls_back_to_whoever_was_asked(self):
        staff = [u for u in self.STAFF if u["id"] != 5]
        self.assertEqual(s.assign_people(task(area="maintenance", assignee_ids=[3]), staff), [3])


class StayRequestTests(unittest.TestCase):
    TODAY = s.dt.date(2026, 10, 29)

    def test_future_request_is_held_until_the_day_before(self):
        self.assertEqual(s.stay_schedule(task(stay_date="2026-11-03"), self.TODAY), ("2026-11-02", True))

    def test_request_for_tomorrow_shows_now(self):
        self.assertEqual(s.stay_schedule(task(stay_date="2026-10-30"), self.TODAY), ("2026-10-29", False))
        self.assertEqual(s.stay_schedule(task(stay_date="2026-10-29"), self.TODAY), ("2026-10-29", False))

    def test_other_tasks_are_untouched(self):
        self.assertEqual(s.stay_schedule(task(stay_date=""), self.TODAY), (None, False))
        self.assertEqual(s.stay_schedule(task(), self.TODAY), (None, False))

    def test_release_moves_only_requests_due(self):
        layout = ({"Deadline": "date"}, {"Upcoming": s.UPCOMING_GROUP, "Due": s.DUE_GROUP})
        items = [{"id": "1", "name": "Early check-in A", "column_values": [{"text": "2026-10-29"}]},
                 {"id": "2", "name": "Late checkout B", "column_values": [{"text": "2026-11-02"}]},
                 {"id": "3", "name": "Overdue C", "column_values": [{"text": "2026-10-27"}]}]
        moves = []

        def fake(q, v=None, **_):
            if "move_item_to_group" in q:
                moves.append((v["item"], v["group"]))
                return {}
            return {"boards": [{"groups": [{"items_page": {"items": items}}]}]}
        with mock.patch.object(s, "board_layout", return_value=layout), mock.patch.object(s, "monday", side_effect=fake), \
                mock.patch.object(s, "DRY_RUN", False):
            released = s.release_upcoming(self.TODAY)
        self.assertEqual(released, ["Early check-in A", "Overdue C"])
        self.assertEqual(moves, [("1", s.DUE_GROUP), ("3", s.DUE_GROUP)])


class GroupTests(unittest.TestCase):
    def test_renamed_groups_still_found_but_missing_task_group_stops_the_run(self):
        cols = {"Person": "p", "Status": "s", "Deadline": "d", "Notes/Updates": "n", "Country": "c"}
        renamed = (cols, {"Renamed": s.TASK_GROUP})
        with mock.patch.object(s, "board_layout", return_value=renamed), mock.patch.object(s, "board_items", return_value=[]):
            self.assertEqual(s.load_board()["group_id"], s.TASK_GROUP)
        with mock.patch.object(s, "board_layout", return_value=(cols, {"Other": "group_x"})), \
                mock.patch.object(s, "board_items", return_value=[]), self.assertRaises(RuntimeError):
            s.load_board()


class PropertyOrderTests(unittest.TestCase):
    def test_regroup_moves_split_tasks_together(self):
        order = [("1", "A"), ("2", "B"), ("3", "A"), ("4", None), ("5", "B"), ("6", "A")]
        self.assertEqual(s.regroup_moves(order), [("3", "1"), ("5", "2"), ("6", "3")])
        self.assertEqual(order, [("1", "A"), ("3", "A"), ("6", "A"), ("2", "B"), ("5", "B"), ("4", None)])
        self.assertEqual(s.regroup_moves(order), [])

    def test_regroup_leaves_tasks_without_property(self):
        self.assertEqual(s.regroup_moves([("1", None), ("2", "A"), ("3", None), ("4", None)]), [])

    def test_new_task_goes_after_same_property(self):
        board = {"board_id": 1, "group_id": "g_other", "cols": dict(COLS),
                 "order": {"g_other": [("10", "100"), ("11", "100"), ("12", "200")]}}
        calls = []

        def fake(q, v=None, **_):
            calls.append((q, v))
            return {"create_item": {"id": "99"}}
        with mock.patch.object(s, "monday", side_effect=fake):
            s.create_item(board, task(), {11}, "", property_ids=[100])
            s.create_item(board, task(), {11}, "", property_ids=[100])
            s.create_item(board, task(), {11}, "", property_ids=[300])
        self.assertEqual([v.get("after") for _, v in calls], ["11", "99", None])
        self.assertNotIn("relative_to", calls[2][0])


class TeamListTests(unittest.TestCase):
    def test_matches_slack_names_by_email(self):
        team = s.team_list([{"id": 11, "name": "Falis", "email": "falis@x.com"},
                            {"id": 12, "name": "Anna", "email": "anna@x.com"}], USERS)
        self.assertEqual(team, "- monday id 11: Falis, Slack name: Falis Ahmed\n- monday id 12: Anna")


class SchemaTests(unittest.TestCase):
    def test_schema_is_strict(self):
        item = s.OUTPUT_SCHEMA["properties"]["tasks"]["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(set(item["required"]), set(item["properties"]))
        json.dumps(s.OUTPUT_SCHEMA)


if __name__ == "__main__":
    unittest.main()


class ArchiveTests(unittest.TestCase):
    def test_moves_only_finished_one_off_tasks(self):
        import archive_tasks as a
        page = {"boards": [{"items_page": {"cursor": None, "items": [
            {"id": "1", "name": "Fixed leak", "group": {"id": s.DONE_GROUP},
             "column_values": [{"id": "status", "text": "Done"}, {"id": "rel", "text": None, "linked_item_ids": ["77"]},
                               {"id": "country", "text": "Canada"}]},
            {"id": "2", "name": "Paid vendor", "group": {"id": s.DUE_GROUP},
             "column_values": [{"id": "status", "text": "Done"}, {"id": "rel", "text": None}]},
            {"id": "3", "name": "Morning check", "group": {"id": "topics"},
             "column_values": [{"id": "status", "text": "Done"}]},
            {"id": "4", "name": "Reply to guest", "group": {"id": s.TASK_GROUP},
             "column_values": [{"id": "status", "text": "Working on it"}]},
        ]}}]}
        with mock.patch.object(a, "monday", return_value=page):
            items = a.finished_items(1, "status", "rel", "country")
        self.assertEqual([(i["id"], i["properties"], i["country"]) for i in items], [(1, [77], "Canada"), (2, [], "?")])

    def test_archive_window(self):
        import archive_tasks as a
        at = lambda h, m=0: s.dt.datetime(2026, 11, 17, h, m, tzinfo=s.LOCAL_TZ)  # noqa: E731
        # The late GitHub nightly run (e.g. 6:23 am) still archives; daytime runs don't.
        self.assertTrue(a.in_archive_window(at(6, 23), 9))
        self.assertTrue(a.in_archive_window(at(22, 5), 9))
        self.assertFalse(a.in_archive_window(at(9), 9))
        self.assertFalse(a.in_archive_window(at(21, 59), 9))
        # The 5-minute scan only archives from 10 pm to midnight.
        self.assertTrue(a.in_archive_window(at(23, 55), 0))
        self.assertFalse(a.in_archive_window(at(0, 5), 0))
        self.assertFalse(a.in_archive_window(at(6, 23), 0))


class MaintenanceRowTests(unittest.TestCase):
    SUB_COLS = {"Person": "person", "Status": "status", "Deadline": "date0", "Notes/Updates": "text_sub"}

    def board(self, rows=None):
        return {"board_id": 1, "done_group_id": "g_done", "updatable": {},
                "cols": {**COLS, "Country": "country", "Category": "cat", "Property Link": "link"},
                "maint": rows if rows is not None else {}}

    def row(self, **subs):
        return {"id": 500, "name": "1456 Evans Blvd", "country": "Canada", "property": 77,
                "subs": {int(k[1:]): {"id": int(k[1:]), "name": k, "status": v[0], "deadline": v[1],
                                      "people": v[2], "assigned": "", "notes": "", "keys": []}
                         for k, v in subs.items()}}

    def fake_monday(self, calls, new_id=900):
        def fake(q, v=None, **_):
            calls.append((q, v))
            if "create_item" in q:
                return {"create_item": {"id": str(new_id)}}
            if "create_subitem" in q:
                return {"create_subitem": {"id": "901"}}
            return {}
        return fake

    def test_row_summary(self):
        row = self.row(s1=("Not done", "2026-11-12", [11]), s2=("Working on it", "2026-11-10", [12]),
                       s3=("Done", "2026-11-01", [13]))
        self.assertEqual(s.row_summary(row), ("Working on it", "2026-11-10", [11, 12]))
        self.assertEqual(s.row_summary(self.row(s1=("Not done", "", []))), ("Not done", None, []))
        self.assertEqual(s.row_summary(self.row(s1=("Done", "", [11]))), ("Done", None, []))

    def test_new_task_joins_its_property_row(self):
        board, calls = self.board({500: self.row(s1=("Not done", "2026-11-12", [11]))}), []
        with mock.patch.object(s, "monday", side_effect=self.fake_monday(calls)), \
                mock.patch.object(s, "subitem_layout", return_value=(self.SUB_COLS, 2)):
            sub_id = s.create_maintenance_task(board, task(title="Fix drawer", deadline="2026-11-10"), {11}, "Quo: x",
                                               [77], "Canada", {77: "1456 Evans Blvd"})
        self.assertEqual(sub_id, 901)
        self.assertFalse(any("create_item" in q for q, _ in calls))  # no new row
        sub_q, sub_v = next((q, v) for q, v in calls if "create_subitem" in q)
        self.assertEqual(sub_v["parent"], 500)
        self.assertEqual(sub_v["name"], "Fix drawer")
        vals = json.loads(sub_v["vals"])
        self.assertEqual(vals["date0"], {"date": "2026-11-10"})
        self.assertEqual(vals["person"], {"personsAndTeams": [{"id": 11, "kind": "person"}]})
        self.assertIn("[slack C1 1760000000.000100]", vals["text_sub"])
        self.assertNotIn("sub_country", vals)  # the subitems board in this test has no Country column
        row_vals = json.loads(next(v for q, v in calls if "change_multiple_column_values" in q)["vals"])
        self.assertEqual(row_vals["date_mm7ytd1z"], {"date": "2026-11-10"})  # earliest open deadline
        self.assertEqual(row_vals["status"], {"label": "Not done"})

    def test_subitem_gets_country_category_and_property(self):
        board, calls = self.board({500: self.row()}), []
        cols = {**self.SUB_COLS, "Country": "sub_country", "Category": "sub_cat", "Property Link": "sub_link"}
        with mock.patch.object(s, "monday", side_effect=self.fake_monday(calls)), \
                mock.patch.object(s, "subitem_layout", return_value=(cols, 2)):
            s.create_maintenance_task(board, task(), {11}, "", [77], "Canada", {77: "1456 Evans Blvd"})
        vals = json.loads(next(v for q, v in calls if "create_subitem" in q)["vals"])
        self.assertEqual(vals["sub_country"], {"label": "Canada"})
        self.assertEqual(vals["sub_cat"], {"label": "Maintenance"})
        self.assertEqual(vals["sub_link"], {"item_ids": [77]})

    def test_first_task_for_a_property_creates_its_row(self):
        board, calls = self.board(), []
        with mock.patch.object(s, "monday", side_effect=self.fake_monday(calls)), \
                mock.patch.object(s, "subitem_layout", return_value=(self.SUB_COLS, 2)):
            s.create_maintenance_task(board, task(), {11}, "", [77], "Canada", {77: "1456 Evans Blvd"})
            s.create_maintenance_task(board, task(title="Other"), {11}, "", [], "USA", {})
        creates = [v for q, v in calls if "create_item" in q]
        self.assertEqual([c["name"] for c in creates], ["1456 Evans Blvd", "No property (USA)"])
        self.assertEqual(creates[0]["group"], s.MAINT_GROUP)
        self.assertEqual(json.loads(creates[0]["vals"])["link"], {"item_ids": [77]})
        self.assertEqual(set(board["maint"]), {900})  # both rows got id 900 from the fake; one entry

    def test_closing_the_last_subitem_closes_the_row(self):
        row = self.row(s1=("Working on it", "2026-11-10", [11]))
        board, calls = self.board({500: row}), []
        board["updatable"][1] = {"id": 1, "parent": 500}
        with mock.patch.object(s, "monday", side_effect=self.fake_monday(calls)), \
                mock.patch.object(s, "subitem_layout", return_value=(self.SUB_COLS, 2)):
            s.apply_task_update(board, 1, "done", "Terry fixed it.", "")
        sub_change = calls[0][1]
        self.assertEqual(sub_change["board"], 2)
        self.assertEqual(json.loads(sub_change["vals"]), {"status": {"label": "Done"}})
        self.assertEqual(calls[1][1], {"item": 1, "body": "Terry fixed it."})
        self.assertEqual(json.loads(calls[2][1]["vals"])["status"], {"label": "Done"})
        self.assertEqual(calls[3][1], {"item": 500, "group": "g_done"})
        self.assertNotIn(500, board["maint"])

    def test_closing_one_of_several_keeps_the_row_open(self):
        row = self.row(s1=("Working on it", "2026-11-10", [11]), s2=("Not done", "2026-11-14", [12]))
        board, calls = self.board({500: row}), []
        board["updatable"][1] = {"id": 1, "parent": 500}
        with mock.patch.object(s, "monday", side_effect=self.fake_monday(calls)), \
                mock.patch.object(s, "subitem_layout", return_value=(self.SUB_COLS, 2)):
            s.apply_task_update(board, 1, "done", "Done.", "")
        self.assertFalse(any("move_item_to_group" in q for q, _ in calls))
        row_vals = json.loads(calls[-1][1]["vals"])
        self.assertEqual(row_vals["date_mm7ytd1z"], {"date": "2026-11-14"})
        self.assertEqual(row_vals["person"], {"personsAndTeams": [{"id": 12, "kind": "person"}]})

    def test_load_board_lists_subitems_not_rows(self):
        items = [{"id": "500", "name": "1456 Evans Blvd", "group": {"id": s.MAINT_GROUP, "title": "Property Maintenance"},
                  "column_values": [{"id": "status", "text": "Not done"}, {"id": "text_mm7xv1hm", "text": ""},
                                    {"id": "country", "text": "Canada"}]}]
        row = self.row(s1=("Not done", "2026-11-10", [11]), s2=("Done", "", []))
        row["subs"][1]["notes"] = "Fix it\n[quo CN1 AC1]"
        row["subs"][1]["keys"] = [("quo", "CN1", "AC1")]
        layout = ({"Person": "person", "Status": "status", "Deadline": "date_mm7ytd1z", "Notes/Updates": "text_mm7xv1hm",
                   "Country": "country"}, {"Active task": s.TASK_GROUP, "Property Maintenance": s.MAINT_GROUP})
        with mock.patch.object(s, "board_layout", return_value=layout), \
                mock.patch.object(s, "board_items", side_effect=lambda b, c, subitems=False: [] if subitems else items), \
                mock.patch.object(s, "maintenance_rows", return_value={500: row}):
            board = s.load_board()
        self.assertEqual(list(board["updatable"]), [1])
        self.assertEqual(board["updatable"][1]["parent"], 500)
        self.assertEqual(board["updatable"][1]["name"], "s1 (at 1456 Evans Blvd)")
        self.assertIn(("quo", "CN1", "AC1"), board["keys"])
        self.assertEqual(board["open_tasks"], [])
