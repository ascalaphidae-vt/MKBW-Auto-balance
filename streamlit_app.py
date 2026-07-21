# -*- coding: utf-8 -*-
"""マリオカートワールド向け、最大24人のレート式チーム分けアプリ。"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

import streamlit as st


MAX_PLAYERS = 24
DEFAULT_RATE = 2000
X_URL = "https://x.com/Ascalaphidae"


@dataclass(frozen=True)
class Player:
    slot: int
    name: str
    rate: int


def format_teams_for_copy(teams: Sequence[Sequence[Player]]) -> str:
    """チーム分け結果を配信・チャットへ貼り付けやすい形式にする。"""
    circled_numbers = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
    lines = []
    for index, team in enumerate(teams):
        number = circled_numbers[index] if index < len(circled_numbers) else f"{index + 1}."
        names = "・".join(player.name for player in sorted(team, key=lambda p: p.rate, reverse=True))
        lines.append(f"{number}{names}")
    return "\n".join(lines)


def choose_team_sizes(player_count: int, target_size: int) -> list[int]:
    """目標人数に最も近く、各チーム2～8人になる人数配分を返す。"""
    if player_count < 4:
        raise ValueError("チーム戦には4人以上必要です。")

    candidates: list[tuple[float, int, list[int]]] = []
    for team_count in range(2, player_count // 2 + 1):
        base, extra = divmod(player_count, team_count)
        sizes = [base + (1 if i < extra else 0) for i in range(team_count)]
        if min(sizes) < 2 or max(sizes) > 8:
            continue
        average_size = player_count / team_count
        candidates.append((abs(average_size - target_size), team_count, sizes))

    if not candidates:
        raise ValueError("この人数では2～8人のチームを2つ以上作れません。")

    # 同点なら、指定人数を超えにくい方を優先する。
    candidates.sort(key=lambda item: (item[0], player_count / item[1] > target_size, item[1]))
    return candidates[0][2]


def _balance_score(teams: Sequence[Sequence[Player]]) -> float:
    averages = [sum(p.rate for p in team) / len(team) for team in teams]
    mean = sum(averages) / len(averages)
    spread = max(averages) - min(averages)
    deviation = math.sqrt(sum((value - mean) ** 2 for value in averages) / len(averages))
    return spread * 10.0 + deviation


def balance_players(
    players: Sequence[Player],
    target_size: int,
    *,
    seed: int | None = None,
    restarts: int = 140,
    fixed_sizes: Sequence[int] | None = None,
) -> list[list[Player]]:
    """人数差を最大1人に保ち、チーム平均レート差を小さくする。"""
    sizes = list(fixed_sizes) if fixed_sizes is not None else choose_team_sizes(len(players), target_size)
    if sum(sizes) != len(players):
        raise ValueError("チーム人数の合計とプレイヤー人数が一致しません。")
    rng = random.Random(seed)
    best_teams: list[list[Player]] | None = None
    best_score = float("inf")

    for _ in range(restarts):
        # 高レート順を基本にしつつ、再実行時に別の同等解も探せるよう微小な揺らぎを加える。
        ordered = sorted(players, key=lambda p: (p.rate + rng.uniform(-35, 35)), reverse=True)
        teams: list[list[Player]] = [[] for _ in sizes]
        totals = [0 for _ in sizes]

        for player in ordered:
            available = [i for i, size in enumerate(sizes) if len(teams[i]) < size]
            rng.shuffle(available)
            team_index = min(
                available,
                key=lambda i: (totals[i] / sizes[i], len(teams[i]) / sizes[i]),
            )
            teams[team_index].append(player)
            totals[team_index] += player.rate

        # チーム人数を変えない1対1交換で局所改善する。
        improved = True
        while improved:
            improved = False
            current_score = _balance_score(teams)
            best_swap: tuple[int, int, int, int] | None = None
            swap_score = current_score
            for a in range(len(teams)):
                for b in range(a + 1, len(teams)):
                    for ia in range(len(teams[a])):
                        for ib in range(len(teams[b])):
                            teams[a][ia], teams[b][ib] = teams[b][ib], teams[a][ia]
                            candidate = _balance_score(teams)
                            teams[a][ia], teams[b][ib] = teams[b][ib], teams[a][ia]
                            if candidate + 1e-9 < swap_score:
                                swap_score = candidate
                                best_swap = (a, ia, b, ib)
            if best_swap is not None:
                a, ia, b, ib = best_swap
                teams[a][ia], teams[b][ib] = teams[b][ib], teams[a][ia]
                improved = True

        score = _balance_score(teams)
        if score < best_score:
            best_score = score
            best_teams = [list(team) for team in teams]

    assert best_teams is not None
    best_teams.sort(key=lambda team: (-len(team), sum(p.rate for p in team)))
    return best_teams


def balance_players_without_remainders(
    players: Sequence[Player],
    target_size: int,
    *,
    seed: int | None = None,
) -> tuple[list[list[Player]], list[Player], float]:
    """下位の端数を除いて均等化し、基礎平均の低いチームから端数を加える。"""
    final_sizes = choose_team_sizes(len(players), target_size)
    team_count = len(final_sizes)
    base_size = min(final_sizes)
    remainder_count = len(players) - (base_size * team_count)

    if remainder_count == 0:
        teams = balance_players(players, target_size, seed=seed, fixed_sizes=final_sizes)
        averages = [sum(p.rate for p in team) / len(team) for team in teams]
        return teams, [], max(averages) - min(averages)

    ordered = sorted(players, key=lambda player: (player.rate, player.slot))
    remainder_players = ordered[:remainder_count]
    core_players = ordered[remainder_count:]
    core_sizes = [base_size] * team_count
    teams = balance_players(core_players, target_size, seed=seed, fixed_sizes=core_sizes)

    core_averages = [sum(player.rate for player in team) / len(team) for team in teams]
    core_average_diff = max(core_averages) - min(core_averages)
    weakest_team_indices = sorted(range(team_count), key=lambda index: core_averages[index])

    # 端数内で最も高い人を、基礎平均が最も低いチームから順番に加える。
    for team_index, player in zip(
        weakest_team_indices,
        sorted(remainder_players, key=lambda item: (item.rate, item.slot), reverse=True),
    ):
        teams[team_index].append(player)

    return teams, remainder_players, core_average_diff


def parse_bulk_players(raw: str) -> tuple[list[tuple[str, int]], list[str]]:
    """「名前:レート」または「名前,レート」の連続入力を解析する。"""
    normalized = (raw or "").translate(str.maketrans("０１２３４５６７８９，；", "0123456789,;"))
    pattern = re.compile(r"([^,:：;；\n]+?)\s*[:：,]\s*(\d+)")
    matches = pattern.findall(normalized)
    parsed: list[tuple[str, int]] = []
    errors: list[str] = []
    seen: set[str] = set()

    for name_raw, rate_raw in matches:
        name = name_raw.strip(" \t\r\n,;；")
        if not name:
            continue
        if name in seen:
            errors.append(f"「{name}」が重複しています。")
            continue
        seen.add(name)
        parsed.append((name, int(rate_raw)))

    if normalized.strip() and not matches:
        errors.append("入力形式を確認してください。例：マリオ:8000, ルイージ:9000")
    if len(parsed) > MAX_PLAYERS:
        errors.append(f"{MAX_PLAYERS}人を超えた分は読み込みませんでした。")
        parsed = parsed[:MAX_PLAYERS]
    return parsed, errors


def _init_state() -> None:
    defaults = {
        "bulk_input": "",
        "target_size": 4,
        "exclude_remainders_from_average": False,
        "teams": [],
        "remainder_players": [],
        "core_average_diff": None,
        "regulars": [],
        "regular_import_text": "",
        "notice": "",
        "assignment_number": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    for i in range(MAX_PLAYERS):
        st.session_state.setdefault(f"name_{i}", "")
        st.session_state.setdefault(f"rate_{i}", DEFAULT_RATE)
        st.session_state.setdefault(f"use_{i}", False)


def _clear_result() -> None:
    st.session_state.teams = []
    st.session_state.remainder_players = []
    st.session_state.core_average_diff = None


def _reset_all() -> None:
    for i in range(MAX_PLAYERS):
        st.session_state[f"name_{i}"] = ""
        st.session_state[f"rate_{i}"] = DEFAULT_RATE
        st.session_state[f"use_{i}"] = False
    st.session_state.bulk_input = ""
    _clear_result()
    st.session_state.notice = "入力をリセットしました。"


def _apply_bulk() -> None:
    parsed, errors = parse_bulk_players(st.session_state.bulk_input)
    if not parsed:
        st.session_state.notice = "読み込める参加者がいませんでした。" + (" " + " ".join(errors) if errors else "")
        return
    for i in range(MAX_PLAYERS):
        if i < len(parsed):
            name, rate = parsed[i]
            st.session_state[f"name_{i}"] = name
            st.session_state[f"rate_{i}"] = rate
            st.session_state[f"use_{i}"] = True
        else:
            st.session_state[f"name_{i}"] = ""
            st.session_state[f"rate_{i}"] = DEFAULT_RATE
            st.session_state[f"use_{i}"] = False
    _clear_result()
    suffix = " " + " ".join(errors) if errors else ""
    st.session_state.notice = f"{len(parsed)}人を読み込みました。{suffix}"


def _selected_players() -> list[Player]:
    result = []
    for i in range(MAX_PLAYERS):
        name = str(st.session_state[f"name_{i}"]).strip()
        if st.session_state[f"use_{i}"] and name:
            result.append(Player(i, name, int(st.session_state[f"rate_{i}"])))
    return result


def _run_assignment() -> None:
    players = _selected_players()
    if len(players) < 4:
        st.session_state.notice = "4人以上を参加ONにしてください。"
        _clear_result()
        return
    names = [player.name for player in players]
    if len(names) != len(set(names)):
        st.session_state.notice = "同じ名前が複数あります。名前を区別してください。"
        _clear_result()
        return
    st.session_state.assignment_number += 1
    seed = random.SystemRandom().randrange(2**63)
    if st.session_state.exclude_remainders_from_average:
        teams, remainder_players, core_average_diff = balance_players_without_remainders(
            players,
            int(st.session_state.target_size),
            seed=seed,
        )
        st.session_state.teams = teams
        st.session_state.remainder_players = remainder_players
        st.session_state.core_average_diff = core_average_diff
    else:
        st.session_state.teams = balance_players(players, int(st.session_state.target_size), seed=seed)
        st.session_state.remainder_players = []
        st.session_state.core_average_diff = None
    st.session_state.winner_team = 0
    st.session_state.notice = f"{len(players)}人を{len(st.session_state.teams)}チームに分けました。"


def _load_regular(name: str, rate: int) -> None:
    for i in range(MAX_PLAYERS):
        if not st.session_state[f"use_{i}"]:
            st.session_state[f"name_{i}"] = name
            st.session_state[f"rate_{i}"] = rate
            st.session_state[f"use_{i}"] = True
            _clear_result()
            st.session_state.notice = f"{name} を参加枠{i + 1}に追加しました。"
            return
    st.session_state.notice = "空いている参加枠がありません。"


def _save_regular() -> None:
    name = str(st.session_state.get("regular_name", "")).strip()
    rate = int(st.session_state.get("regular_rate", DEFAULT_RATE))
    if not name:
        st.session_state.notice = "登録する名前を入力してください。"
        return
    current = [item for item in st.session_state.regulars if item[0] != name]
    current.append((name, rate))
    st.session_state.regulars = sorted(current, key=lambda item: item[0].lower())
    st.session_state.notice = f"{name} を常連リストに登録しました。"


def _delete_regular(name: str) -> None:
    st.session_state.regulars = [item for item in st.session_state.regulars if item[0] != name]
    st.session_state.notice = f"{name} を常連リストから削除しました。"


def _import_regulars() -> None:
    parsed, errors = parse_bulk_players(st.session_state.regular_import_text)
    if parsed:
        merged = {name: rate for name, rate in st.session_state.regulars}
        for name, rate in parsed:
            merged[name] = rate
        st.session_state.regulars = sorted(merged.items(), key=lambda item: item[0].lower())
        st.session_state.notice = f"{len(parsed)}件の常連データを読み込みました。"
    if errors:
        st.session_state.notice += " " + " ".join(errors)


def _update_winner_rates() -> None:
    teams: list[list[Player]] = st.session_state.teams
    if not teams:
        st.session_state.notice = "先にチーム分けをしてください。"
        return
    winner_index = int(st.session_state.winner_team)
    multiplier = float(st.session_state.rate_multiplier)
    for player in teams[winner_index]:
        key = f"rate_{player.slot}"
        st.session_state[key] = int(round(st.session_state[key] * multiplier))
    _clear_result()
    st.session_state.notice = f"チーム{winner_index + 1}のレートを更新しました。"


def _render_css() -> None:
    st.markdown(
        """
        <style>
        :root { --red:#ff4d5f; --blue:#45d5ff; --yellow:#ffe66d; }
        .stApp {
          background: radial-gradient(circle at 10% 5%, rgba(255,77,95,.17), transparent 28rem),
                      radial-gradient(circle at 90% 10%, rgba(69,213,255,.15), transparent 30rem),
                      linear-gradient(145deg, #090b13, #111727 55%, #080a11);
        }
        [data-testid="stMainBlockContainer"] { max-width: 1500px; padding-top: 3.7rem; }
        h1 { background:linear-gradient(90deg,var(--red),var(--yellow),var(--blue));
             -webkit-background-clip:text; -webkit-text-fill-color:transparent; }
        [data-testid="stForm"], [data-testid="stVerticalBlockBorderWrapper"] {
          border-radius:18px; border-color:rgba(69,213,255,.25); background:rgba(12,16,28,.72);
        }
        .stButton button { border-radius:12px; font-weight:700; }
        [data-testid="stMetric"] { background:rgba(255,255,255,.045); border-radius:12px; padding:.65rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app() -> None:
    st.set_page_config(page_title="マリカワ オートバランス", page_icon="🏁", layout="wide")
    _init_state()
    _render_css()

    st.markdown(
        f"""
        <h1 style="margin-bottom:0.2rem;">🏁 マリカワ オートバランス！</h1>
        <div style="font-size:0.95rem; opacity:0.85; margin-bottom:1rem;">
          by <a href="{X_URL}" target="_blank" style="text-decoration:none;">あすとらふぃーだ</a> 
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("最大24人・2～8人チーム対応。参加人数が割り切れない場合も自動で人数を調整します。")
    st.markdown(
        """
        レートに応じてチーム分けを行い、勝利チームのレートを更新できます。

        - 一括入力で反映した枠は、自動的に参加ONになります。
        - 個別入力は名前を一通り入れた後レートを入力するのがオススメです。
        - 参加ONかつ名前が入っているプレイヤーだけを使用します。
        - 本アプリは非公式のファンメイドツールです。
        """
    )

    if st.session_state.notice:
        st.info(st.session_state.notice)
        st.session_state.notice = ""

    st.subheader("1. 参加者を入力")
    st.text_area(
        "一括入力（名前:レート または 名前,レート）",
        key="bulk_input",
        height=105,
        placeholder="マリオ:8000, ルイージ:9000, ピーチ:9500\nキノピオ:7500",
    )
    bulk_a, bulk_b = st.columns(2)
    bulk_a.button("一括入力を反映", type="primary", use_container_width=True, on_click=_apply_bulk)
    bulk_b.button("すべてリセット", use_container_width=True, on_click=_reset_all)

    st.markdown("#### 個別入力")
    with st.form("players_form", clear_on_submit=False):
        for start in range(0, MAX_PLAYERS, 4):
            columns = st.columns(4)
            for offset, column in enumerate(columns):
                i = start + offset
                with column:
                    st.markdown(f"**参加枠 {i + 1}**")
                    st.text_input("名前", key=f"name_{i}", label_visibility="collapsed", placeholder="名前")
                    st.number_input("レート", min_value=0, max_value=99999, step=50, key=f"rate_{i}")
                    st.checkbox("参加する", key=f"use_{i}")

        st.slider("1チームの目安人数", min_value=2, max_value=8, key="target_size")
        st.checkbox("端数を平均に含めない", key="exclude_remainders_from_average")
        submitted = st.form_submit_button("バランスよくチーム分け", type="primary", use_container_width=True)
    if submitted:
        _run_assignment()
        st.rerun()

    teams: list[list[Player]] = st.session_state.teams
    if teams:
        st.subheader("2. チーム分け結果")
        all_averages = [sum(p.rate for p in team) / len(team) for team in teams]
        metric_a, metric_b, metric_c = st.columns(3)
        metric_a.metric("参加人数", f"{sum(len(team) for team in teams)}人")
        metric_b.metric("チーム数", f"{len(teams)}チーム")
        if st.session_state.exclude_remainders_from_average:
            remainder_players: list[Player] = st.session_state.remainder_players
            core_average_diff = st.session_state.core_average_diff
            metric_c.metric(
                "平均レート差＋端数プレイヤー",
                f"{core_average_diff:.1f} ＋ {len(remainder_players)}人",
            )
            if remainder_players:
                metric_c.caption(
                    "端数：" + "・".join(
                        player.name
                        for player in sorted(remainder_players, key=lambda item: item.rate, reverse=True)
                    )
                )
        else:
            metric_c.metric("平均レート差", f"{max(all_averages) - min(all_averages):.1f}")

        for row_start in range(0, len(teams), 3):
            columns = st.columns(3)
            for offset, column in enumerate(columns):
                index = row_start + offset
                if index >= len(teams):
                    continue
                team = teams[index]
                total = sum(player.rate for player in team)
                with column:
                    with st.container(border=True):
                        st.markdown(f"### チーム {index + 1}")
                        st.caption(f"{len(team)}人 / 合計 {total:,} / 平均 {total / len(team):,.1f}")
                        for player in sorted(team, key=lambda p: p.rate, reverse=True):
                            st.write(f"🏎️ {player.name}　`{player.rate:,}`")

        st.button("同じ条件でもう一度分ける", use_container_width=True, on_click=_run_assignment)

        st.markdown("#### 勝利チームのレート更新（任意）")
        update_a, update_b, update_c = st.columns([2, 2, 1])
        with update_a:
            st.selectbox(
                "勝利チーム",
                options=list(range(len(teams))),
                format_func=lambda index: f"チーム {index + 1}",
                key="winner_team",
            )
        with update_b:
            st.number_input("倍率（1.03 = 3%増）", min_value=0.0, max_value=10.0, value=1.03, step=0.01, key="rate_multiplier")
        with update_c:
            st.markdown("&nbsp;", unsafe_allow_html=True)
            st.button("更新", type="primary", use_container_width=True, on_click=_update_winner_rates)

        st.markdown("#### 📋 コピー用テキスト")
        st.caption("テキスト欄を選択して、そのまま配信概要欄やチャットなどへコピーできます。")
        st.text_area(
            "チーム分け結果（コピー用）",
            value=format_teams_for_copy(teams),
            height=max(120, 34 * len(teams) + 24),
            key=f"team_copy_text_{st.session_state.assignment_number}",
        )

    st.divider()
    st.subheader("常連プレイヤー")
    with st.form("regular_form", clear_on_submit=False):
        reg_a, reg_b, reg_c = st.columns([2, 1, 1])
        reg_a.text_input("名前", key="regular_name")
        reg_b.number_input("レート", min_value=0, max_value=99999, step=50, value=DEFAULT_RATE, key="regular_rate")
        reg_c.markdown("&nbsp;", unsafe_allow_html=True)
        reg_c.form_submit_button("登録 / 上書き", type="primary", use_container_width=True, on_click=_save_regular)

    for index, (name, rate) in enumerate(st.session_state.regulars):
        reg_cols = st.columns([3, 1, 1, 1])
        reg_cols[0].write(f"**{name}**")
        reg_cols[1].write(f"`{rate:,}`")
        reg_cols[2].button("参加に追加", key=f"load_{index}_{name}", use_container_width=True, on_click=_load_regular, args=(name, rate))
        reg_cols[3].button("削除", key=f"delete_{index}_{name}", use_container_width=True, on_click=_delete_regular, args=(name,))

    if st.session_state.regulars:
        export_text = "\n".join(f"{name}:{rate}" for name, rate in st.session_state.regulars)
        st.download_button("常連リストを書き出す", export_text, "mkw-regulars.txt", "text/plain")

    with st.expander("常連リストをインポート"):
        st.caption("書き出したテキスト、または「名前：レート」を1行ずつ貼り付けてください。")
        st.text_area(
            "インポートする常連リスト",
            key="regular_import_text",
            height=120,
            placeholder="マリオ：8000\nルイージ：9000",
        )
        st.button("インポートする", use_container_width=True, on_click=_import_regulars)

    with st.expander("端数があるときの分け方"):
        st.write(
            "指定した人数は目安です。全チームを2～8人に収め、人数差が最大1人になるチーム数を自動選択します。"
            "例として11人を4人チーム指定にすると、4人・4人・3人の3チームになります。"
            "人数が異なるチーム同士では、合計値ではなく1人あたりの平均レートを優先して調整します。"
        )


if __name__ == "__main__":
    render_app()
