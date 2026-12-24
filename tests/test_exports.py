import json
import zipfile

import pytest

from threadrecall.exports import read_export


def node(key, parent, children, role, text, **message):
    return key, {"id": key, "parent": parent, "children": children, "message": role and {
        "author": {"role": role}, "content": {"content_type": "text", "parts": [text]}, "metadata": {}, **message}}


def chatgpt(title="Trip", turns=(("user", "I live in Mysuru."), ("assistant", "Nice.")), at=1767225600.0):
    nodes = [node("root", None, ["n0"], None, "")]
    for number, (role, text) in enumerate(turns):
        nodes.append(node(f"n{number}", f"n{number - 1}" if number else "root", [f"n{number + 1}"], role, text,
                          create_time=at + 60 * number))
    return {"conversation_id": f"id-{title}", "title": title, "create_time": at, "current_node": f"n{len(turns) - 1}",
            "mapping": dict(nodes)}


def texts(chat):
    return [(turn.role, turn.text) for turn in chat.turns]


def test_reads_a_zip_with_numbered_parts(tmp_path):
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("x/conversations-000.json", json.dumps([chatgpt("Late", at=1772323200.0)]))
        archive.writestr("x/conversations-001.json", json.dumps([chatgpt("Early")]))
        archive.writestr("x/shared_conversations.json", "[]")
        archive.writestr("x/picture.png", b"\x89PNG")
    early, late = read_export(path)
    assert (early.title, late.title) == ("Early", "Late")
    assert early.turns[1].created_at == "2026-01-01T00:01:00.000+00:00"


def test_reads_a_claude_export(tmp_path):
    path = tmp_path / "conversations.json"
    path.write_text(json.dumps([{"uuid": "u1", "name": "", "created_at": "2026-02-05T08:00:00Z", "chat_messages": [
        {"sender": "human", "text": "We go to Munnar in May.", "content": []},
        {"sender": "assistant", "text": "", "content": [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": "Good."}]},
    ]}]), encoding="utf-8")
    (chat,) = read_export(path)
    assert (chat.title, texts(chat)) == ("No title", [("user", "We go to Munnar in May."), ("assistant", "Good.")])


def test_follows_only_the_version_seen_last(tmp_path):
    chat = chatgpt(turns=[("user", "old question"), ("assistant", "old reply")])
    chat["mapping"]["root"]["children"].append("m0")
    chat["mapping"].update([node("m0", "root", ["m1"], "user", "new question"), node("m1", "m0", [], "assistant", "new reply")])
    path = tmp_path / "conversations.json"
    for current in ("m1", None):
        chat["current_node"] = current
        path.write_text(json.dumps([chat]), encoding="utf-8")
        assert texts(read_export(path)[0]) == [("user", "new question"), ("assistant", "new reply")]


def test_leaves_out_hidden_steps_and_joins_the_reply(tmp_path):
    chat = chatgpt(turns=[("user", "Plot it"), ("assistant", "I start."), ("tool", "output"), ("assistant", "import x"),
                          ("assistant", "Done\ue200cite\ue202turn0search1\ue201, **see** above【3†source】."), ("user", "hidden")])
    chat["mapping"]["n3"]["message"]["recipient"] = "python"
    chat["mapping"]["n5"]["message"]["metadata"] = {"is_visually_hidden_from_conversation": True}
    chat["mapping"]["n0"]["message"]["content"] = {"content_type": "multimodal_text", "parts": [{"asset": 1}, "Plot it"]}
    path = tmp_path / "conversations.json"
    path.write_text(json.dumps([chat]), encoding="utf-8")
    assert texts(read_export(path)[0]) == [("user", "Plot it"), ("assistant", "I start.\nDone, see above.")]


def test_a_photo_or_a_pasted_text_keeps_its_place(tmp_path):
    chat = chatgpt(turns=[("user", "What cream helps?"), ("assistant", "Use a plain cream."), ("user", ""),
                          ("assistant", "This looks like ringworm."), ("user", "")])
    chat["mapping"]["n2"]["message"]["content"] = {"content_type": "multimodal_text", "parts": [{"asset_pointer": "x"}]}
    chat["mapping"]["n4"]["message"]["metadata"] = {"attachments": [{"name": "blood test.pdf"}]}
    path = tmp_path / "conversations.json"
    path.write_text(json.dumps([chat]), encoding="utf-8")
    assert [text for _, text in texts(read_export(path)[0])] == [
        "What cream helps?", "Use a plain cream.", "[image]", "This looks like ringworm.", "[blood test.pdf]"]

    messages = [{"sender": "human", "text": "Check this", "attachments": [{"file_name": "", "extracted_content": "My name is Asha."}]},
                {"sender": "assistant", "text": "Fine."},
                {"sender": "human", "text": "", "attachments": [{"file_name": "a.txt", "extracted_content": "I live in Kochi."}]},
                {"sender": "assistant", "text": "Better."}, {"sender": "human", "text": "", "files": [{"file_name": "x.png"}]}]
    path.write_text(json.dumps([{"uuid": "u1", "name": "Skin", "chat_messages": messages}]), encoding="utf-8")
    assert [text for _, text in texts(read_export(path)[0])] == [
        "Check this\nMy name is Asha.", "Fine.", "I live in Kochi.", "Better.", "[x.png]"]


def test_a_loop_in_the_tree_ends(tmp_path):
    chat = chatgpt()
    chat["mapping"]["root"]["parent"] = "n1"
    path = tmp_path / "conversations.json"
    path.write_text(json.dumps([chat]), encoding="utf-8")
    assert len(read_export(path)) == 1


@pytest.mark.parametrize("content, message", [("hello", "not an export"), ("[]", "no chats"), ("null", "no chats"), ('{"a": 1}', "no chats")])
def test_explains_a_wrong_file(tmp_path, content, message):
    path = tmp_path / "file.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_export(path)


def test_explains_a_zip_without_chats(tmp_path):
    path = tmp_path / "photos.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(ValueError, match="no conversations.json"):
        read_export(path)
