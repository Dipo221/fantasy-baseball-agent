"""ESPN Fantasy Baseball 代碼對照（對照 MLB 官方 box score 驗證過）。"""

LEAGUE_ID = 1063027670
SEASON = 2026
MY_TEAM_ID = 2

# 先發欄位代碼；16 = 板凳、17 = 傷兵名單，這兩個不計入比分
SLOTS = {0: "C", 1: "1B", 2: "2B", 3: "3B", 4: "SS", 5: "OF", 6: "2B/SS", 7: "1B/3B", 8: "LF", 9: "CF",
         10: "RF", 11: "DH", 12: "UTIL", 13: "P", 14: "SP", 15: "RP", 16: "BE", 17: "IL", 19: "IF"}
BENCH_SLOTS = {16, 17}

POSITIONS = {1: "SP", 2: "C", 3: "1B", 4: "2B", 5: "3B", 6: "SS", 7: "LF", 8: "CF", 9: "RF", 10: "DH", 11: "RP"}

# statId → 名稱（只列聯盟計分會用到、或寫戰報需要的）
BATTING = {0: "AB", 1: "H", 3: "2B", 4: "3B", 5: "HR", 10: "BB", 16: "PA", 20: "R", 21: "RBI", 23: "SB", 24: "CS",
           27: "K"}
PITCHING = {33: "GS", 34: "OUTS", 35: "BF", 37: "H", 39: "BB", 45: "ER", 46: "HR", 48: "K", 53: "W", 54: "L", 57: "SV",
            58: "BS", 60: "HLD", 62: "CG", 63: "QS"}
# 其他計分項目（2026-11-09 用 MLB 官方紀錄逐筆驗證）：6 = 長打數（2B+3B+HR）、30 = 完全打擊、72 = 守備失誤
BATTING.update({6: "XBH", 30: "CYC"})
FIELDING = {72: "E"}
# 自訂代碼（ESPN 沒有、不計分）：觸身球、高飛犧牲打，算 OBP／OPS 用（11-27 從 MLB 逐場紀錄補進快照，scripts/add_obp_stats.py）
EXTRA_BATTING = {1001: "HBP", 1002: "SF"}

# 自訂代碼（不是 ESPN 的）：當天打了幾場（只有雙重賽才記，值為 2）
GAMES = 999
