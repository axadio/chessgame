import atexit
import logging
import os
import random
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import chess

logger = logging.getLogger(__name__)

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

PST = {
    chess.PAWN: [
        0, 0, 0, 0, 0, 0, 0, 0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
        5, 5, 10, 25, 25, 10, 5, 5,
        0, 0, 0, 20, 20, 0, 0, 0,
        5, -5, -10, 0, 0, -10, -5, 5,
        5, 10, 10, -20, -20, 10, 10, 5,
        0, 0, 0, 0, 0, 0, 0, 0,
    ],
    chess.KNIGHT: [
        -50, -40, -30, -30, -30, -30, -40, -50,
        -40, -20, 0, 0, 0, 0, -20, -40,
        -30, 0, 10, 15, 15, 10, 0, -30,
        -30, 5, 15, 20, 20, 15, 5, -30,
        -30, 0, 15, 20, 20, 15, 0, -30,
        -30, 5, 10, 15, 15, 10, 5, -30,
        -40, -20, 0, 5, 5, 0, -20, -40,
        -50, -40, -30, -30, -30, -30, -40, -50,
    ],
    chess.BISHOP: [
        -20, -10, -10, -10, -10, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 10, 10, 5, 0, -10,
        -10, 5, 5, 10, 10, 5, 5, -10,
        -10, 0, 10, 10, 10, 10, 0, -10,
        -10, 10, 10, 10, 10, 10, 10, -10,
        -10, 5, 0, 0, 0, 0, 5, -10,
        -20, -10, -10, -10, -10, -10, -10, -20,
    ],
    chess.ROOK: [
        0, 0, 0, 5, 5, 0, 0, 0,
        5, 10, 10, 10, 10, 10, 10, 5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        0, 0, 0, 5, 5, 0, 0, 0,
    ],
    chess.QUEEN: [
        -20, -10, -10, -5, -5, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 5, 5, 5, 0, -10,
        -5, 0, 5, 5, 5, 5, 0, -5,
        0, 0, 5, 5, 5, 5, 0, -5,
        -10, 5, 5, 5, 5, 5, 0, -10,
        -10, 0, 5, 0, 0, 0, 0, -10,
        -20, -10, -10, -5, -5, -10, -10, -20,
    ],
    chess.KING: [
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -30, -40, -40, -50, -50, -40, -40, -30,
        -20, -30, -30, -40, -40, -30, -30, -20,
        -10, -20, -20, -20, -20, -20, -20, -10,
        20, 20, 0, 0, 0, 0, 20, 20,
        20, 30, 10, 0, 0, 10, 30, 20,
    ],
}

STOCKFISH_ENV_VAR = "STOCKFISH_EXECUTABLE"
STOCKFISH_RELATIVE_PATHS = [
    Path("tools/stockfish/dist/stockfish/stockfish-windows-x86-64.exe"),
    Path("tools/stockfish/stockfish-windows-x86-64.exe"),
]
STOCKFISH_TIMEOUTS = {
    1: 0.05,
    2: 0.2,
    3: 0.8,
    4: 2.5,
    5: 8.0, # Much more time for level 5
}
STOCKFISH_SKILL_LEVELS = {
    1: 0,
    2: 5,
    3: 10,
    4: 15,
    5: 20,
}
STOCKFISH_THREADS = max(1, min((os.cpu_count() or 1), 4))
STOCKFISH_HASH_MB = 32


def evaluate_board(board: chess.Board) -> int:
    if board.is_checkmate():
        return -9999 if board.turn == chess.WHITE else 9999
    if board.is_stalemate() or board.is_insufficient_material():
        return 0

    score = 0
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if not piece:
            continue

        value = PIECE_VALUES[piece.piece_type] * 100
        pst_value = PST[piece.piece_type][sq if piece.color == chess.WHITE else chess.square_mirror(sq)]
        value += pst_value
        score += value if piece.color == chess.WHITE else -value
    return score


def order_moves(board: chess.Board, moves: list[chess.Move]) -> list[chess.Move]:
    def move_value(move: chess.Move) -> int:
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim and attacker:
                return 10 * PIECE_VALUES[victim.piece_type] - PIECE_VALUES[attacker.piece_type]
            return 0
        if board.gives_check(move):
            return 5
        return 0

    return sorted(moves, key=move_value, reverse=True)


class TimeoutException(Exception):
    pass


class LegacyChessAI:
    def __init__(self):
        self.transposition_table: Dict[str, Tuple[int, int]] = {}

    def get_best_move(self, board: chess.Board, level: int) -> Optional[chess.Move]:
        if board.is_game_over():
            return None

        time_limits = {1: 0.1, 2: 0.5, 3: 1.0, 4: 2.0, 5: 3.5}
        max_time = time_limits.get(level, 1.0)
        use_move_ordering = level >= 3
        use_quiescence = level >= 3
        use_tt = level >= 4

        best_move = None
        start_time = time.time()
        maximizing = board.turn == chess.WHITE

        try:
            for depth in range(1, 11):
                score, move = self.minimax(
                    board,
                    depth,
                    -float("inf"),
                    float("inf"),
                    maximizing,
                    use_move_ordering,
                    use_quiescence,
                    use_tt,
                    start_time,
                    max_time,
                )
                if move:
                    best_move = move

                if level == 1 and depth >= 2:
                    break
                if level == 2 and depth >= 3:
                    break
        except TimeoutException:
            pass

        if not best_move:
            legal_moves = list(board.legal_moves)
            if legal_moves:
                best_move = random.choice(legal_moves)

        return best_move

    def minimax(
        self,
        board: chess.Board,
        depth: int,
        alpha: float,
        beta: float,
        maximizing: bool,
        use_move_ordering: bool,
        use_quiescence: bool,
        use_tt: bool,
        start_time: float,
        max_time: float,
    ) -> Tuple[int, Optional[chess.Move]]:
        if time.time() - start_time > max_time:
            raise TimeoutException()

        if depth == 0:
            if use_quiescence and (board.is_check() or any(board.is_capture(move) for move in board.legal_moves)):
                return self.quiescence(board, alpha, beta, maximizing, start_time, max_time), None
            return evaluate_board(board), None

        if board.is_game_over():
            return evaluate_board(board), None

        zobrist = board.fen()
        if use_tt and zobrist in self.transposition_table:
            tt_depth, tt_score = self.transposition_table[zobrist]
            if tt_depth >= depth:
                return tt_score, None

        legal_moves = list(board.legal_moves)
        legal_moves = order_moves(board, legal_moves) if use_move_ordering else random.sample(legal_moves, len(legal_moves))

        best_move = None
        if maximizing:
            max_eval = -float("inf")
            for move in legal_moves:
                board.push(move)
                score, _ = self.minimax(
                    board,
                    depth - 1,
                    alpha,
                    beta,
                    False,
                    use_move_ordering,
                    use_quiescence,
                    use_tt,
                    start_time,
                    max_time,
                )
                board.pop()
                if score > max_eval:
                    max_eval = score
                    best_move = move
                alpha = max(alpha, score)
                if beta <= alpha:
                    break
            if use_tt:
                self.transposition_table[zobrist] = (depth, max_eval)
            return max_eval, best_move

        min_eval = float("inf")
        for move in legal_moves:
            board.push(move)
            score, _ = self.minimax(
                board,
                depth - 1,
                alpha,
                beta,
                True,
                use_move_ordering,
                use_quiescence,
                use_tt,
                start_time,
                max_time,
            )
            board.pop()
            if score < min_eval:
                min_eval = score
                best_move = move
            beta = min(beta, score)
            if beta <= alpha:
                break
        if use_tt:
            self.transposition_table[zobrist] = (depth, min_eval)
        return min_eval, best_move

    def quiescence(
        self,
        board: chess.Board,
        alpha: float,
        beta: float,
        maximizing: bool,
        start_time: float,
        max_time: float,
    ) -> int:
        if time.time() - start_time > max_time:
            raise TimeoutException()

        stand_pat = evaluate_board(board)
        if maximizing:
            if stand_pat >= beta:
                return int(beta)
            alpha = max(alpha, stand_pat)
        else:
            if stand_pat <= alpha:
                return int(alpha)
            beta = min(beta, stand_pat)

        captures = [move for move in board.legal_moves if board.is_capture(move)]
        captures = order_moves(board, captures) if maximizing else captures

        if maximizing:
            for move in captures:
                board.push(move)
                score = self.quiescence(board, alpha, beta, False, start_time, max_time)
                board.pop()
                if score >= beta:
                    return int(beta)
                alpha = max(alpha, score)
            return int(alpha)

        for move in captures:
            board.push(move)
            score = self.quiescence(board, alpha, beta, True, start_time, max_time)
            board.pop()
            if score <= alpha:
                return int(alpha)
            beta = min(beta, score)
        return int(beta)


class StockfishAI:
    def __init__(self):
        self._process: Optional[subprocess.Popen] = None
        self._engine_path: Optional[Path] = None
        self._lock = threading.Lock()

    def _resolve_engine_path(self) -> Optional[Path]:
        env_path = os.environ.get(STOCKFISH_ENV_VAR)
        candidates = []
        if env_path:
            candidates.append(Path(env_path))

        base_dir = Path(__file__).resolve().parent.parent
        for relative_path in STOCKFISH_RELATIVE_PATHS:
            candidates.append(base_dir / relative_path)

        which_path = shutil.which("stockfish")
        if which_path:
            candidates.append(Path(which_path))

        for candidate in candidates:
            if candidate.exists() and candidate.is_file():
                return candidate
        return None

    def available(self) -> bool:
        return self._resolve_engine_path() is not None

    def _read_until(self, expected: str):
        if not self._process or not self._process.stdout:
            raise RuntimeError("Stockfish process ishga tushmagan")

        while True:
            line = self._process.stdout.readline()
            if not line:
                raise RuntimeError("Stockfish javobi uzildi")
            if line.strip() == expected:
                return

    def _send_command(self, command: str):
        if not self._process or not self._process.stdin:
            raise RuntimeError("Stockfish process ishga tushmagan")

        self._process.stdin.write(f"{command}\n")
        self._process.stdin.flush()

    def _ensure_engine(self) -> subprocess.Popen:
        engine_path = self._resolve_engine_path()
        if not engine_path:
            raise FileNotFoundError("Stockfish executable topilmadi")

        if self._process and self._process.poll() is None and self._engine_path == engine_path:
            return self._process

        if self._process:
            self.close()

        self._process = subprocess.Popen(
            [str(engine_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._engine_path = engine_path
        self._send_command("uci")
        self._read_until("uciok")
        self._send_command(f"setoption name Threads value {STOCKFISH_THREADS}")
        self._send_command(f"setoption name Hash value {STOCKFISH_HASH_MB}")
        self._send_command("isready")
        self._read_until("readyok")
        return self._process

    def close(self):
        if self._process:
            try:
                self._send_command("quit")
                self._process.wait(timeout=3)
            except Exception:
                logger.warning("Stockfish process'ni yopishda xato bo'ldi")
            finally:
                self._process = None
                self._engine_path = None

    def get_best_move(self, board: chess.Board, level: int) -> Optional[chess.Move]:
        if board.is_game_over():
            return None

        difficulty = max(1, min(int(level), 5))

        # Level 1: 25% chance of a random move to make it "stupid"
        if difficulty == 1 and random.random() < 0.25:
            legal_moves = list(board.legal_moves)
            if legal_moves:
                return random.choice(legal_moves)

        with self._lock:
            self._ensure_engine()
            self._send_command("ucinewgame")
            self._send_command("isready")
            self._read_until("readyok")

            if difficulty == 5:
                # Level 5: Full power
                self._send_command("setoption name UCI_LimitStrength value false")
                self._send_command("setoption name Skill Level value 20")
            else:
                # Other levels: Restricted strength
                self._send_command("setoption name UCI_LimitStrength value true")
                # Minimum UCI_Elo is 1320.
                elo = 1320 + (difficulty - 1) * 300 # 1320, 1620, 1920, 2220
                self._send_command(f"setoption name UCI_Elo value {elo}")
                self._send_command(f"setoption name Skill Level value {STOCKFISH_SKILL_LEVELS[difficulty]}")

            self._send_command("isready")
            self._read_until("readyok")
            self._send_command(f"position fen {board.fen()}")
            move_time_ms = max(20, int(STOCKFISH_TIMEOUTS[difficulty] * 1000))
            self._send_command(f"go movetime {move_time_ms}")

            if not self._process or not self._process.stdout:
                return None

            while True:
                line = self._process.stdout.readline()
                if not line:
                    raise RuntimeError("Stockfish bestmove qaytarmadi")
                stripped = line.strip()
                if not stripped.startswith("bestmove "):
                    continue

                best_move = stripped.split()[1]
                if best_move == "(none)":
                    return None
                return chess.Move.from_uci(best_move)


legacy_ai = LegacyChessAI()
stockfish_ai = StockfishAI()
atexit.register(stockfish_ai.close)


def get_ai_move(fen: str, difficulty: int = 3) -> str | None:
    board = chess.Board(fen)
    move = None

    try:
        move = stockfish_ai.get_best_move(board, difficulty)
    except Exception:
        logger.warning("Stockfish ishlamadi, fallback AI ishlatilmoqda")
        move = legacy_ai.get_best_move(board, difficulty)

    if move:
        return move.uci()
    return None
