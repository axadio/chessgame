import chess
import random
from typing import Dict, Tuple, Optional

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

# Piece-Square Tables (PST) - Simple values to encourage center control and development
PST = {
    chess.PAWN: [
        0,  0,  0,  0,  0,  0,  0,  0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
        5,  5, 10, 25, 25, 10,  5,  5,
        0,  0,  0, 20, 20,  0,  0,  0,
        5, -5,-10,  0,  0,-10, -5,  5,
        5, 10, 10,-20,-20, 10, 10,  5,
        0,  0,  0,  0,  0,  0,  0,  0
    ],
    chess.KNIGHT: [
        -50,-40,-30,-30,-30,-30,-40,-50,
        -40,-20,  0,  0,  0,  0,-20,-40,
        -30,  0, 10, 15, 15, 10,  0,-30,
        -30,  5, 15, 20, 20, 15,  5,-30,
        -30,  0, 15, 20, 20, 15,  0,-30,
        -30,  5, 10, 15, 15, 10,  5,-30,
        -40,-20,  0,  5,  5,  0,-20,-40,
        -50,-40,-30,-30,-30,-30,-40,-50
    ],
    chess.BISHOP: [
        -20,-10,-10,-10,-10,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5, 10, 10,  5,  0,-10,
        -10,  5,  5, 10, 10,  5,  5,-10,
        -10,  0, 10, 10, 10, 10,  0,-10,
        -10, 10, 10, 10, 10, 10, 10,-10,
        -10,  5,  0,  0,  0,  0,  5,-10,
        -20,-10,-10,-10,-10,-10,-10,-20
    ],
    chess.ROOK: [
        0,  0,  0,  5,  5,  0,  0,  0,
        5, 10, 10, 10, 10, 10, 10,  5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        0,  0,  0,  5,  5,  0,  0,  0
    ],
    chess.QUEEN: [
        -20,-10,-10, -5, -5,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5,  5,  5,  5,  0,-10,
        -5,  0,  5,  5,  5,  5,  0, -5,
        0,  0,  5,  5,  5,  5,  0, -5,
        -10,  5,  5,  5,  5,  5,  0,-10,
        -10,  0,  5,  0,  0,  0,  0,-10,
        -20,-10,-10, -5, -5,-10,-10,-20
    ],
    chess.KING: [
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -20,-30,-30,-40,-40,-30,-30,-20,
        -10,-20,-20,-20,-20,-20,-20,-10,
        20, 20,  0,  0,  0,  0, 20, 20,
        20, 30, 10,  0,  0, 10, 30, 20
    ]
}

def evaluate_board(board: chess.Board) -> int:
    if board.is_checkmate():
        if board.turn == chess.WHITE:
            return -9999
        else:
            return 9999
    if board.is_stalemate() or board.is_insufficient_material():
        return 0

    score = 0
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece:
            val = PIECE_VALUES[piece.piece_type] * 100
            # Add PST value
            pst_val = PST[piece.piece_type][sq if piece.color == chess.WHITE else chess.square_mirror(sq)]
            val += pst_val
            
            if piece.color == chess.WHITE:
                score += val
            else:
                score -= val
    return score

def order_moves(board: chess.Board, moves: list) -> list:
    """Order moves: captures first (MVV-LVA), then checks, then others."""
    def move_value(move):
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim:
                return 10 * PIECE_VALUES[victim.piece_type] - PIECE_VALUES[attacker.piece_type]
            else:
                return 0  # en passant or something
        elif board.gives_check(move):
            return 5
        else:
            return 0
    return sorted(moves, key=move_value, reverse=True)

class ChessAI:
    def __init__(self):
        self.transposition_table: Dict[str, Tuple[int, int]] = {}  # fen -> (depth, score)

    def get_best_move(self, board: chess.Board, level: int) -> Optional[chess.Move]:
        if board.is_game_over():
            return None

        depths = {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}
        depth = depths.get(level, 3)

        use_move_ordering = level >= 3
        use_quiescence = level >= 3
        use_tt = level == 5

        maximizing = board.turn == chess.WHITE
        _, move = self.minimax(board, depth, -float('inf'), float('inf'), maximizing, use_move_ordering, use_quiescence, use_tt)
        return move

    def minimax(self, board: chess.Board, depth: int, alpha: float, beta: float, maximizing: bool,
                use_move_ordering: bool, use_quiescence: bool, use_tt: bool) -> Tuple[int, Optional[chess.Move]]:
        if depth == 0:
            if use_quiescence and (board.is_check() or any(board.is_capture(move) for move in board.legal_moves)):
                return self.quiescence(board, alpha, beta, maximizing), None
            return evaluate_board(board), None

        if board.is_game_over():
            return evaluate_board(board), None

        # Check transposition table
        zobrist = board.fen()
        if use_tt and zobrist in self.transposition_table:
            tt_depth, tt_score = self.transposition_table[zobrist]
            if tt_depth >= depth:
                return tt_score, None

        legal_moves = list(board.legal_moves)
        if use_move_ordering:
            legal_moves = order_moves(board, legal_moves)
        else:
            random.shuffle(legal_moves)

        best_move = None
        if maximizing:
            max_eval = -float('inf')
            for move in legal_moves:
                board.push(move)
                score, _ = self.minimax(board, depth - 1, alpha, beta, False, use_move_ordering, use_quiescence, use_tt)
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
        else:
            min_eval = float('inf')
            for move in legal_moves:
                board.push(move)
                score, _ = self.minimax(board, depth - 1, alpha, beta, True, use_move_ordering, use_quiescence, use_tt)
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

    def quiescence(self, board: chess.Board, alpha: float, beta: float, maximizing: bool) -> int:
        stand_pat = evaluate_board(board)
        if maximizing:
            if stand_pat >= beta:
                return beta
            if alpha < stand_pat:
                alpha = stand_pat
        else:
            if stand_pat <= alpha:
                return alpha
            if beta > stand_pat:
                beta = stand_pat

        # Only consider captures
        captures = [move for move in board.legal_moves if board.is_capture(move)]
        captures = order_moves(board, captures) if maximizing else captures

        if maximizing:
            for move in captures:
                board.push(move)
                score = self.quiescence(board, alpha, beta, False)
                board.pop()
                if score >= beta:
                    return beta
                if score > alpha:
                    alpha = score
            return alpha
        else:
            for move in captures:
                board.push(move)
                score = self.quiescence(board, alpha, beta, True)
                board.pop()
                if score <= alpha:
                    return alpha
                if score < beta:
                    beta = score
            return beta

# Global AI instance
ai = ChessAI()

def get_ai_move(fen: str, difficulty: int = 3) -> str | None:
    """
    Get AI move based on difficulty level.
    Difficulty: 1-5 (1 = easiest, 5 = hardest)
    Each level corresponds to search depth.
    """
    board = chess.Board(fen)
    move = ai.get_best_move(board, difficulty)
    if move:
        return move.uci()
    return None
