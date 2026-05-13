import chess
import chess.engine
import json
import random
from datetime import timedelta
from django.contrib.auth import authenticate, login, logout
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect, csrf_exempt
from django.conf import settings

import csv
import io
import qrcode
from io import BytesIO
import base64

from .models import User, Message, Game, Desk, Friendship, MatchmakingQueue, MultiplayerGame
from .ai_engine import get_ai_move

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect("main_game")
        else:
            return render(request, 'chess/welcome.html', {'login_error': 'Invalid credentials'})
    return render(request, 'chess/welcome.html')

def register_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        profile_photo = request.FILES.get("profile_photo")
        
        if username and password and not User.objects.filter(username=username).exists():
            user = User.objects.create_user(username=username, password=password)
            if profile_photo:
                user.profilephoto = profile_photo
                user.save()
            login(request, user)
    return redirect("main_game")
    return render(request, 'chess/welcome.html')

def logout_view(request):
    logout(request)
    return redirect("main_game")

def main_game(request):
    if not request.user.is_authenticated:
        return redirect("login")

    active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
    online_user_ids = set()
    for session in active_sessions:
        try:
            data = session.get_decoded()
            user_id = data.get("_auth_user_id")
            if user_id:
                online_user_ids.add(int(user_id))
        except: continue

    # Statistika
    total_users = User.objects.count()
    today_joined = User.objects.filter(joinedtime__date=timezone.now().date()).count()
    in_game_count = MultiplayerGame.objects.filter(status=MultiplayerGame.STATUS_ACTIVE).count()
    
    # Leaderboard: Top 10 o'yinchilar
    leaderboard = User.objects.all().order_by('-rating')[:10]

    context = {
        "total_users": total_users,
        "today_joined": today_joined,
        "in_game_count": in_game_count,
        "avatar_url": request.user.profilephoto.url if request.user.profilephoto else None,
        "user_rating": request.user.rating,
        "leaderboard": leaderboard,
    }
    return render(request, 'chess/main.html', context)

def play(request):
    if not request.user.is_authenticated:
        return redirect("login")

    # teng reytingli haqiqiy raqibni topish
    opponents = list(User.objects.exclude(pk=request.user.pk).exclude(username='AI_Bot'))
    if opponents:
        opponent = min(opponents, key=lambda u: abs(u.rating - request.user.rating))
    else:
        opponent = User.objects.filter(username='AI_Bot').first()
        if not opponent:
            opponent = User.objects.create_user(username='AI_Bot', password='ai_bot_password')
            opponent.rating = 1000
            opponent.is_active = False
            opponent.save()

    game = Game.objects.create(whites=request.user, blacks=opponent)
    request.session['current_game_id'] = game.id

    context = {
        'time_options': [3, 5, 10, '∞'],
        'user': request.user,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'user_rating': request.user.rating,
        'opponent': opponent,
        'game_type': 'real',
    }
    return render(request, 'chess/play.html', context)

def play_with_ai(request):
    if not request.user.is_authenticated:
        return redirect("login")

    # Difficulty 1-5 qabul qilish
    try:
        difficulty = int(request.GET.get('difficulty', 3))
        if difficulty < 1 or difficulty > 5:
            difficulty = 3
    except (ValueError, TypeError):
        difficulty = 3

    ai_user, _ = User.objects.get_or_create(username='AI_Bot', defaults={'rating': 1000, 'is_active': False})
    game = Game.objects.create(whites=request.user, blacks=ai_user)
    request.session['current_game_id'] = game.id

    context = {
        'difficulty': difficulty,
        'difficulty_name': {1: 'Juda Yengil', 2: 'Yengil', 3: "O'rtacha", 4: 'Qattiq', 5: 'Juda Qattiq'}[difficulty],
        'user': request.user,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'avatar_color': '#3b82f6',
        'user_rating': request.user.rating,
        'opponent': ai_user,
        'game_type': 'ai',
    }
    return render(request, 'chess/play-with-ai.html', context)

def details(request):
    return render(request, 'chess/details.html')

@csrf_protect
def ai_move(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        fen = data.get('fen')
        difficulty = data.get('difficulty', 3)
        
        # Convert to int if string
        if isinstance(difficulty, str):
            try:
                difficulty = int(difficulty)
            except ValueError:
                difficulty = 3
        
        if not fen:
            return JsonResponse({'error': 'Missing FEN'}, status=400)

        ai_move_uci = get_ai_move(fen, difficulty)
        if not ai_move_uci:
            return JsonResponse({'error': 'No legal AI move found'}, status=400)

        return JsonResponse({'move': ai_move_uci})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


TIME_CONTROL_OPTIONS = [
    {'value': 60, 'label': '1 daqiqa'},
    {'value': 180, 'label': '3 daqiqa'},
    {'value': 300, 'label': '5 daqiqa'},
    {'value': 600, 'label': '10 daqiqa'},
    {'value': 0, 'label': 'Cheksiz'},
]

TIME_CONTROL_VALUES = {option['value'] for option in TIME_CONTROL_OPTIONS}
MULTIPLAYER_START_FEN = chess.STARTING_FEN
DRAW_OFFER_CACHE_TTL = 60 * 60 * 24


def serialize_user_card(user):
    return {
        'id': user.id,
        'username': user.username,
        'rating': user.rating,
        'avatar_url': user.profilephoto.url if user.profilephoto else None,
    }


def get_user_friends(user):
    return User.objects.filter(friended_by_links__user=user).order_by('username')


def ensure_mutual_friendship(user, friend):
    Friendship.objects.get_or_create(user=user, friend=friend)
    Friendship.objects.get_or_create(user=friend, friend=user)


def clear_active_queue(user):
    MatchmakingQueue.objects.filter(
        user=user,
        status=MatchmakingQueue.STATUS_SEARCHING,
    ).update(status=MatchmakingQueue.STATUS_CANCELLED)


def get_draw_offer_cache_key(game_id):
    return f'multiplayer_draw_offer_{game_id}'


def set_pending_draw_offer(game_id, user_id):
    cache.set(get_draw_offer_cache_key(game_id), user_id, DRAW_OFFER_CACHE_TTL)


def get_pending_draw_offer_user(game):
    user_id = cache.get(get_draw_offer_cache_key(game.id))
    if user_id is None:
        return None
    
    # Keshda string ko'rinishida saqlangan bo'lishi mumkinligini hisobga olamiz
    try:
        user_id = int(user_id)
    except (ValueError, TypeError):
        return None

    if user_id == game.whites_id:
        return game.whites
    if user_id == game.blacks_id:
        return game.blacks
    return None


def clear_pending_draw_offer(game_id):
    cache.delete(get_draw_offer_cache_key(game_id))


def create_multiplayer_game(white_player, black_player, time_control_seconds, is_rated):
    game = Game.objects.create(whites=white_player, blacks=black_player)
    multiplayer = MultiplayerGame.objects.create(
        game=game,
        is_rated=is_rated,
        time_control_seconds=time_control_seconds,
        current_fen=MULTIPLAYER_START_FEN,
        turn='w',
        white_time_remaining=time_control_seconds or None,
        black_time_remaining=time_control_seconds or None,
        status=MultiplayerGame.STATUS_ACTIVE,
        last_move_at=timezone.now(),
    )
    clear_pending_draw_offer(game.id)
    return game, multiplayer


def apply_clock_decay(multiplayer):
    if multiplayer.time_control_seconds == 0 or not multiplayer.last_move_at or multiplayer.status != MultiplayerGame.STATUS_ACTIVE:
        return

    now = timezone.now()
    elapsed = int((now - multiplayer.last_move_at).total_seconds())
    if elapsed <= 0:
        return

    if multiplayer.turn == 'w' and multiplayer.white_time_remaining is not None:
        multiplayer.white_time_remaining = max(0, multiplayer.white_time_remaining - elapsed)
    elif multiplayer.turn == 'b' and multiplayer.black_time_remaining is not None:
        multiplayer.black_time_remaining = max(0, multiplayer.black_time_remaining - elapsed)
    multiplayer.last_move_at = now


def get_multiplayer_for_user(game_id, user, lock=False):
    queryset = MultiplayerGame.objects.select_related(
        'game__whites',
        'game__blacks',
    )
    if lock:
        queryset = queryset.select_for_update()

    multiplayer = queryset.filter(game_id=game_id).first()
    if not multiplayer:
        return None, None

    game = multiplayer.game
    if user not in [game.whites, game.blacks]:
        return None, None

    return multiplayer, game


def finish_multiplayer_game(multiplayer, winner=None, result=''):
    multiplayer.status = MultiplayerGame.STATUS_FINISHED
    multiplayer.result = result
    clear_pending_draw_offer(multiplayer.game_id)
    multiplayer.save(update_fields=['status', 'result', 'updated_at'])

    game = multiplayer.game
    game.winner = winner
    if game.startedtime:
        game.duration = int((timezone.now() - game.startedtime).total_seconds())
    game.save(update_fields=['winner', 'duration'])

    if multiplayer.is_rated:
        moves_count = game.desk_moves.count()
        if winner == game.whites:
            white_delta = calculate_rating_change(game.whites, 'win', moves_count, opponent=game.blacks)
            black_delta = -white_delta
            game.whites.rating = max(0, game.whites.rating + white_delta)
            game.blacks.rating = max(0, game.blacks.rating + black_delta)
            game.whites.save(update_fields=['rating'])
            game.blacks.save(update_fields=['rating'])
        elif winner == game.blacks:
            black_delta = calculate_rating_change(game.blacks, 'win', moves_count, opponent=game.whites)
            white_delta = -black_delta
            game.whites.rating = max(0, game.whites.rating + white_delta)
            game.blacks.rating = max(0, game.blacks.rating + black_delta)
            game.whites.save(update_fields=['rating'])
            game.blacks.save(update_fields=['rating'])
        elif result == 'draw':
            # Draw results in 0 change in this new system
            pass


def find_public_match(queue_entry):
    return MatchmakingQueue.objects.select_related('user').filter(
        mode=MatchmakingQueue.MODE_PUBLIC,
        status=MatchmakingQueue.STATUS_SEARCHING,
        time_control_seconds=queue_entry.time_control_seconds,
    ).exclude(user=queue_entry.user).order_by('created_at').first()


def multiplayer(request):
    if not request.user.is_authenticated:
        return redirect("login")

    context = {
        'user': request.user,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'avatar_color': '#3b82f6',
        'user_rating': request.user.rating,
        'time_options': TIME_CONTROL_OPTIONS,
    }
    return render(request, 'chess/multiplayer.html', context)


def friends(request):
    if not request.user.is_authenticated:
        return redirect("login")

    friends = list(get_user_friends(request.user))
    incoming_challenges = MatchmakingQueue.objects.filter(
        target_friend=request.user,
        mode=MatchmakingQueue.MODE_FRIEND,
        status=MatchmakingQueue.STATUS_SEARCHING,
    ).select_related('user').order_by('-created_at')

    context = {
        'user': request.user,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'user_rating': request.user.rating,
        'friends': friends,
        'incoming_challenges': incoming_challenges,
        'time_options': TIME_CONTROL_OPTIONS,
    }
    return render(request, 'chess/friends.html', context)


@csrf_protect
def add_friend(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        username = data.get('username', '').strip()
        friend = User.objects.filter(username__iexact=username).exclude(pk=request.user.pk).first()
        if not friend:
            return JsonResponse({'error': 'Foydalanuvchi topilmadi'}, status=404)

        if Friendship.objects.filter(user=request.user, friend=friend).exists():
            return JsonResponse({'error': 'Siz allaqachon do\'stsiz'}, status=400)
            
        if Message.objects.filter(sender=request.user, recipient=friend, is_friend_request=True).exists():
            return JsonResponse({'error': 'So\'rov allaqachon yuborilgan'}, status=400)

        Message.objects.create(
            sender=request.user,
            recipient=friend,
            is_friend_request=True,
            is_system=True,
            text="Sizga do'stlik taklifi yubordi."
        )
        return JsonResponse({'success': True, 'message': 'Do\'stlik so\'rovi yuborildi!'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def send_friend_challenge(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        friend_id = int(data.get('friend_id'))
        time_control = int(data.get('time_control'))
        if time_control not in TIME_CONTROL_VALUES:
            return JsonResponse({'error': 'Noto\'g\'ri vaqt nazorati'}, status=400)

        friend = get_user_friends(request.user).filter(id=friend_id).first()
        if not friend:
            return JsonResponse({'error': 'Bu foydalanuvchi do\'stlar ro\'yxatida yo\'q'}, status=404)

        clear_active_queue(request.user)
        MatchmakingQueue.objects.filter(
            user=request.user,
            mode=MatchmakingQueue.MODE_FRIEND,
            target_friend=friend,
            status=MatchmakingQueue.STATUS_SEARCHING,
        ).update(status=MatchmakingQueue.STATUS_CANCELLED)

        challenge = MatchmakingQueue.objects.create(
            user=request.user,
            mode=MatchmakingQueue.MODE_FRIEND,
            time_control_seconds=time_control,
            target_friend=friend,
            status=MatchmakingQueue.STATUS_SEARCHING,
        )
        
        # O'yinga taklif xabarini ham yaratish
        Message.objects.create(
            sender=request.user,
            recipient=friend,
            text=f"O'yinga taklif: {time_control} soniya",
            is_invite=True,
            challenge_id=challenge.id
        )
        
        return JsonResponse({'success': True, 'challenge_id': challenge.id})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def send_friend_message(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        friend_id = int(data.get('friend_id'))
        text = data.get('text', '').strip()

        if not text:
            return JsonResponse({'error': 'Xabar matni bo\'sh bo\'lmasin'}, status=400)
        if len(text) > 500:
            return JsonResponse({'error': 'Xabar juda uzun'}, status=400)

        friend = get_user_friends(request.user).filter(id=friend_id).first()
        if not friend:
            return JsonResponse({'error': 'Bu foydalanuvchi do\'stlar ro\'yxatida yo\'q'}, status=404)

        Message.objects.create(
            sender=request.user,
            recipient=friend,
            text=text,
        )
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def respond_friend_challenge(request, challenge_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        action = data.get('action')
        challenge = MatchmakingQueue.objects.select_related('user', 'target_friend').filter(
            id=challenge_id,
            target_friend=request.user,
            mode=MatchmakingQueue.MODE_FRIEND,
        ).first()
        if not challenge or challenge.status != MatchmakingQueue.STATUS_SEARCHING:
            return JsonResponse({'error': 'Challenge topilmadi yoki eskirgan'}, status=404)

        if action == 'decline':
            challenge.status = MatchmakingQueue.STATUS_CANCELLED
            challenge.save(update_fields=['status', 'updated_at'])
            return JsonResponse({'success': True})

        with transaction.atomic():
            challenge = MatchmakingQueue.objects.select_for_update().get(id=challenge.id)
            if challenge.status != MatchmakingQueue.STATUS_SEARCHING:
                return JsonResponse({'error': 'Challenge band'}, status=409)

            clear_active_queue(request.user)
            clear_active_queue(challenge.user)
            white_player, black_player = random.sample([challenge.user, request.user], 2)
            game, multiplayer_game = create_multiplayer_game(
                white_player,
                black_player,
                challenge.time_control_seconds,
                is_rated=False,
            )
            challenge.status = MatchmakingQueue.STATUS_MATCHED
            challenge.matched_game = game
            challenge.save(update_fields=['status', 'matched_game', 'updated_at'])

        return JsonResponse({'success': True, 'game_id': multiplayer_game.game_id})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def matchmaking_join(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        time_control = int(data.get('time_control'))
        if time_control not in TIME_CONTROL_VALUES:
            return JsonResponse({'error': 'Noto\'g\'ri vaqt nazorati'}, status=400)

        clear_active_queue(request.user)
        with transaction.atomic():
            queue_entry = MatchmakingQueue.objects.create(
                user=request.user,
                mode=MatchmakingQueue.MODE_PUBLIC,
                time_control_seconds=time_control,
                status=MatchmakingQueue.STATUS_SEARCHING,
            )

            candidates = MatchmakingQueue.objects.select_for_update().select_related('user').filter(
                mode=MatchmakingQueue.MODE_PUBLIC,
                status=MatchmakingQueue.STATUS_SEARCHING,
                time_control_seconds=time_control,
            ).exclude(user=request.user).order_by('created_at')

            opponent_queue = next(
                (candidate for candidate in candidates if abs(candidate.user.rating - request.user.rating) <= 300),
                None,
            )

            if opponent_queue:
                white_player, black_player = random.sample([request.user, opponent_queue.user], 2)
                game, multiplayer_game = create_multiplayer_game(
                    white_player,
                    black_player,
                    time_control,
                    is_rated=True,
                )
                queue_entry.status = MatchmakingQueue.STATUS_MATCHED
                queue_entry.matched_game = game
                queue_entry.save(update_fields=['status', 'matched_game', 'updated_at'])
                opponent_queue.status = MatchmakingQueue.STATUS_MATCHED
                opponent_queue.matched_game = game
                opponent_queue.save(update_fields=['status', 'matched_game', 'updated_at'])
                return JsonResponse({'success': True, 'matched': True, 'game_id': multiplayer_game.game_id})

        return JsonResponse({'success': True, 'matched': False})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def matchmaking_cancel(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    clear_active_queue(request.user)
    return JsonResponse({'success': True})


def matchmaking_status(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    active_queue = MatchmakingQueue.objects.filter(
        user=request.user,
        status=MatchmakingQueue.STATUS_SEARCHING,
    ).order_by('-created_at').first()
    matched_queue = MatchmakingQueue.objects.filter(
        user=request.user,
        status=MatchmakingQueue.STATUS_MATCHED,
        matched_game__isnull=False,
        matched_game__multiplayer__status__in=[
            MultiplayerGame.STATUS_WAITING,
            MultiplayerGame.STATUS_ACTIVE,
        ],
    ).order_by('-updated_at').first()

    incoming = MatchmakingQueue.objects.filter(
        target_friend=request.user,
        mode=MatchmakingQueue.MODE_FRIEND,
        status=MatchmakingQueue.STATUS_SEARCHING,
    ).select_related('user').order_by('-created_at')

    return JsonResponse({
        'searching': bool(active_queue),
        'mode': active_queue.mode if active_queue else None,
        'time_control': active_queue.time_control_seconds if active_queue else None,
        'matched_game_id': matched_queue.matched_game_id if matched_queue else None,
        'incoming_challenges': [
            {
                'id': challenge.id,
                'from_user': serialize_user_card(challenge.user),
                'time_control': challenge.time_control_seconds,
            }
            for challenge in incoming
        ],
    })


def multiplayer_game(request, game_id):
    if not request.user.is_authenticated:
        return redirect("login")

    multiplayer_entry = MultiplayerGame.objects.select_related('game__whites', 'game__blacks').filter(game_id=game_id).first()
    if not multiplayer_entry:
        return redirect("multiplayer")

    game = multiplayer_entry.game
    if request.user not in [game.whites, game.blacks]:
        return redirect("multiplayer")

    request.session['current_game_id'] = game.id
    player_color = 'w' if game.whites_id == request.user.id else 'b'
    opponent = game.blacks if player_color == 'w' else game.whites

    context = {
        'game': game,
        'opponent': opponent,
        'player_color': player_color,
        'time_control': multiplayer_entry.time_control_seconds,
        'is_rated': multiplayer_entry.is_rated,
        'user_rating': request.user.rating,
    }
    return render(request, 'chess/multiplayer-game.html', context)


def multiplayer_state(request, game_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    multiplayer_entry, game = get_multiplayer_for_user(game_id, request.user)
    if not multiplayer_entry:
        return JsonResponse({'error': 'Game not found'}, status=404)

    apply_clock_decay(multiplayer_entry)
    timeout_winner = None
    timeout_result = ''
    if multiplayer_entry.status == MultiplayerGame.STATUS_ACTIVE and multiplayer_entry.time_control_seconds:
        if multiplayer_entry.white_time_remaining == 0:
            timeout_winner = game.blacks
            timeout_result = 'time'
        elif multiplayer_entry.black_time_remaining == 0:
            timeout_winner = game.whites
            timeout_result = 'time'

    if timeout_result:
        finish_multiplayer_game(multiplayer_entry, winner=timeout_winner, result=timeout_result)
    else:
        multiplayer_entry.save(update_fields=[
            'white_time_remaining',
            'black_time_remaining',
            'last_move_at',
            'updated_at',
        ])

    pending_draw_offer_by = get_pending_draw_offer_user(game)
    moves = list(game.desk_moves.order_by('id').values('movefrom', 'moveto'))
    return JsonResponse({
        'game_id': game.id,
        'status': multiplayer_entry.status,
        'fen': multiplayer_entry.current_fen,
        'turn': multiplayer_entry.turn,
        'white': serialize_user_card(game.whites),
        'black': serialize_user_card(game.blacks),
        'white_time_remaining': multiplayer_entry.white_time_remaining,
        'black_time_remaining': multiplayer_entry.black_time_remaining,
        'time_control': multiplayer_entry.time_control_seconds,
        'is_rated': multiplayer_entry.is_rated,
        'moves': moves,
        'result': multiplayer_entry.result,
        'pending_draw_offer_by': serialize_user_card(pending_draw_offer_by) if pending_draw_offer_by else None,
        'chat_messages': [
            {
                'sender': msg.sender.username,
                'text': msg.text,
                'time': msg.time.strftime('%H:%M'),
                'is_me': msg.sender_id == request.user.id
            }
            for msg in game.game_messages.order_by('id')
        ]
    })


@csrf_protect
def multiplayer_move(request, game_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        with transaction.atomic():
            multiplayer_entry, game = get_multiplayer_for_user(game_id, request.user, lock=True)
            if not multiplayer_entry:
                return JsonResponse({'error': 'Ruxsat yo\'q'}, status=403)
            if multiplayer_entry.status != MultiplayerGame.STATUS_ACTIVE:
                return JsonResponse({'error': 'O\'yin tugagan'}, status=400)

            player_color = 'w' if game.whites_id == request.user.id else 'b'
            if multiplayer_entry.turn != player_color:
                return JsonResponse({'error': 'Navbat sizda emas'}, status=409)

            apply_clock_decay(multiplayer_entry)
            if multiplayer_entry.time_control_seconds and (
                (player_color == 'w' and multiplayer_entry.white_time_remaining == 0) or
                (player_color == 'b' and multiplayer_entry.black_time_remaining == 0)
            ):
                winner = game.blacks if player_color == 'w' else game.whites
                finish_multiplayer_game(multiplayer_entry, winner=winner, result='time')
                return JsonResponse({'error': 'Vaqt tugadi'}, status=409)

            board = chess.Board(multiplayer_entry.current_fen)
            promotion = data.get('promotion', 'q')
            move = chess.Move.from_uci(f"{data.get('from')}{data.get('to')}{promotion if promotion else ''}")
            if move not in board.legal_moves:
                move = chess.Move.from_uci(f"{data.get('from')}{data.get('to')}")
            if move not in board.legal_moves:
                return JsonResponse({'error': 'Noqonuniy yurish'}, status=400)

            board.push(move)
            Desk.objects.create(
                game=game,
                movefrom=data.get('from'),
                moveto=data.get('to'),
            )

            multiplayer_entry.current_fen = board.fen()
            multiplayer_entry.turn = 'b' if player_color == 'w' else 'w'
            multiplayer_entry.last_move_at = timezone.now()
            clear_pending_draw_offer(game.id)

            winner = None
            result = ''
            if board.is_checkmate():
                winner = request.user
                result = 'checkmate'
            elif board.is_stalemate() or board.is_insufficient_material() or board.can_claim_draw():
                result = 'draw'

            if result:
                finish_multiplayer_game(multiplayer_entry, winner=winner, result=result)
            else:
                multiplayer_entry.save(update_fields=['current_fen', 'turn', 'last_move_at', 'updated_at'])

        return JsonResponse({'success': True, 'fen': board.fen(), 'status': multiplayer_entry.status})
    except MultiplayerGame.DoesNotExist:
        return JsonResponse({'error': 'Game not found'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def multiplayer_action(request, game_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        action = data.get('action')

        with transaction.atomic():
            multiplayer_entry, game = get_multiplayer_for_user(game_id, request.user, lock=True)
            if not multiplayer_entry:
                return JsonResponse({'error': 'Game not found'}, status=404)
            if multiplayer_entry.status != MultiplayerGame.STATUS_ACTIVE:
                return JsonResponse({'error': 'O\'yin tugagan'}, status=400)
            pending_draw_offer_user = get_pending_draw_offer_user(game)

            if action == 'offer_draw':
                if pending_draw_offer_user and pending_draw_offer_user.id == request.user.id:
                    return JsonResponse({'error': 'Durang taklifi allaqachon yuborilgan'}, status=409)
                set_pending_draw_offer(game.id, request.user.id)
                return JsonResponse({'success': True, 'action': action})

            if action == 'cancel_draw':
                if not pending_draw_offer_user or pending_draw_offer_user.id != request.user.id:
                    return JsonResponse({'error': 'Bekor qilinadigan taklif topilmadi'}, status=404)
                clear_pending_draw_offer(game.id)
                return JsonResponse({'success': True, 'action': action})

            if action == 'resign':
                winner = game.blacks if game.whites_id == request.user.id else game.whites
                finish_multiplayer_game(multiplayer_entry, winner=winner, result='resign')
                return JsonResponse({'success': True, 'action': action})

            return JsonResponse({'error': 'Noma\'lum action'}, status=400)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def multiplayer_draw_response(request, game_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        action = data.get('action')

        with transaction.atomic():
            multiplayer_entry, game = get_multiplayer_for_user(game_id, request.user, lock=True)
            if not multiplayer_entry:
                return JsonResponse({'error': 'Game not found'}, status=404)
            if multiplayer_entry.status != MultiplayerGame.STATUS_ACTIVE:
                return JsonResponse({'error': 'O\'yin tugagan'}, status=400)
            pending_draw_offer_user = get_pending_draw_offer_user(game)
            if not pending_draw_offer_user:
                return JsonResponse({'error': 'Aktiv durang taklifi yo\'q'}, status=404)
            if pending_draw_offer_user.id == request.user.id:
                return JsonResponse({'error': 'O\'z taklifingizga javob bera olmaysiz'}, status=400)

            if action == 'accept':
                finish_multiplayer_game(multiplayer_entry, winner=None, result='draw')
                return JsonResponse({'success': True, 'action': action})

            if action == 'decline':
                clear_pending_draw_offer(game.id)
                return JsonResponse({'success': True, 'action': action})

            return JsonResponse({'error': 'Noma\'lum action'}, status=400)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


def calculate_rating_change(player, game_result, moves_count, opponent=None, blunders=0, good_moves=0):
    """
    Rating calculation based on user formula:
    4 * (moves / 100) - (blunders * 3)
    Max 16 points. +2 bonus for beating higher rated.
    """
    if game_result == 'draw':
        return 0
    
    # Base points
    base = 10
    
    # Bonus from formula
    formula_bonus = 4 * (moves_count / 100.0) - (blunders * 3)
    
    # Rating difference bonus
    rating_diff_bonus = 0
    if game_result == 'win' and opponent and opponent.rating > player.rating:
        rating_diff_bonus = 2
    elif game_result == 'loss' and opponent and opponent.rating < player.rating:
        # If losing to lower rated, additional penalty
        rating_diff_bonus = 2 # Will be subtracted later
    
    if game_result == 'win':
        total = base + formula_bonus + rating_diff_bonus
        return int(min(max(total, 1), 16))
    else:
        # Loss is inverse of win calculation
        total = base + formula_bonus + rating_diff_bonus
        return -int(min(max(total, 1), 16))

@csrf_protect
def game_result(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    
    try:
        data = json.loads(request.body)
        result = data.get('result')  # 'win', 'loss', 'draw'
        moves_count = data.get('moves_count', 0)
        game_id = request.session.get('current_game_id')
        
        game = Game.objects.filter(id=game_id).first()
        
        # AI o'yin uchun reytingga ta'sir qilmashlik
        is_ai_game = game and game.blacks.username == 'AI_Bot'
        
        if not is_ai_game:
            # Faqat real o'yinlar uchun rating update qilish
            rating_change = calculate_rating_change(request.user, result, moves_count)
            request.user.rating = max(0, request.user.rating + rating_change)
            request.user.save()
        else:
            rating_change = 0

        return JsonResponse({
            'success': True,
            'new_rating': request.user.rating,
            'rating_change': rating_change,
            'games_played': 0,
            'games_won': 0,
            'is_ai_game': is_ai_game
        })

    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@csrf_protect
def save_move(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        data = json.loads(request.body)
        game_id = request.session.get('current_game_id')
        game = Game.objects.filter(id=game_id).first()
        if not game:
            return JsonResponse({'error': 'Game not found'}, status=404)

        Desk.objects.create(
            game=game,
            movefrom=data.get('movefrom', ''),
            moveto=data.get('moveto', ''),
        )

        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@csrf_protect
def download_desk(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    game_id = request.session.get('current_game_id')
    game = Game.objects.filter(id=game_id).first()
    if not game:
        return JsonResponse({'error': 'Game not found'}, status=404)

    moves = Desk.objects.filter(game=game).order_by('id')
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'movefrom', 'moveto', 'movetime'])
    for move in moves:
        writer.writerow([move.id, move.movefrom, move.moveto, move.movetime])

    response = HttpResponse(output.getvalue(), content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="desk_moves.csv"'
    return response

@csrf_protect
def clear_desk(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    game_id = request.session.get('current_game_id')
    game = Game.objects.filter(id=game_id).first()
    if not game:
        return JsonResponse({'error': 'Game not found'}, status=404)

    Desk.objects.filter(game=game).delete()
    return JsonResponse({'success': True})

@csrf_protect
def profile(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":
        if request.FILES.get("avatar"):
            request.user.profilephoto = request.FILES["avatar"]
            request.user.save()
        return redirect("profile")

    context = {
        "avatar_url": request.user.profilephoto.url if request.user.profilephoto else None,
        "user_rating": request.user.rating,
    }
    return render(request, 'chess/profile.html', context)


def donate(request):
    qr_data = "00020101021140440012qr-online.uz01186r0QY8Yrb5HA2v0aBc0202115204531153038605802UZ5910AO\"PAYNET\"6008Tashkent610610002164280002uz0106PAYNET0208Toshkent80520012qr-online.uz03097120207070419marketing@paynet.uz63041FBE"
    
    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Convert to base64
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    img_str = base64.b64encode(buffer.getvalue()).decode()
    
    return render(request, 'chess/donate.html', {'qr_code': img_str})

def settings(request):
    if not request.user.is_authenticated:
        return redirect("login")

    if request.method == "POST":
        user = request.user
        if request.FILES.get("avatar"):
            user.profilephoto = request.FILES["avatar"]
            user.save()

        # Yangi sozlamalar
        board_theme = request.POST.get("board_theme")
        if board_theme:
            user.board_theme = board_theme
        
        user.sound_enabled = request.POST.get("sound_enabled") == "on"
        user.notifications_enabled = request.POST.get("notifications_enabled") == "on"
        
        ui_mode = request.POST.get("ui_mode")
        if ui_mode in ['dark', 'light']:
            user.ui_mode = ui_mode
            
        user.save()

        language = request.POST.get("language")
        if language in ['uz', 'en', 'ru']:
            request.session['language'] = language

        old_password = request.POST.get("old_password")
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")
        if old_password and new_password and confirm_password:
            if user.check_password(old_password):
                if new_password == confirm_password:
                    user.set_password(new_password)
                    user.save()

        return redirect("settings")

    context = {
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'user_rating': request.user.rating,
        'current_language': request.session.get('language', 'uz'),
    }
    return render(request, 'chess/settings.html', context)

def messages(request):
    if not request.user.is_authenticated:
        return redirect("login")

    user_messages = Message.objects.filter(
        Q(recipient=request.user, is_system=True) | Q(user=request.user)
    ).order_by('-time')
    
    context = {
        'messages': user_messages,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'user_rating': request.user.rating,
    }
    return render(request, 'chess/messages.html', context)


@csrf_protect
def get_chat_messages(request, friend_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
        
    try:
        friend = User.objects.get(id=friend_id)
        messages = Message.objects.filter(
            Q(sender=request.user, recipient=friend) | Q(sender=friend, recipient=request.user)
        ).order_by('time')
        
        # Barcha eskirgan challengelarni tekshirish (2 daqiqa = 120 soniya)
        from django.utils import timezone
        now = timezone.now()
        
        msg_data = []
        for msg in messages:
            is_expired = False
            invite_status = 'pending'
            if msg.is_invite and msg.challenge_id:
                try:
                    challenge = MatchmakingQueue.objects.get(id=msg.challenge_id)
                    if challenge.status != MatchmakingQueue.STATUS_SEARCHING:
                        is_expired = True
                        invite_status = 'accepted_or_cancelled'
                    elif (now - msg.time).total_seconds() > 120:
                        is_expired = True
                        invite_status = 'expired'
                        # challenge ni bekor qilish
                        challenge.status = MatchmakingQueue.STATUS_EXPIRED
                        challenge.save(update_fields=['status'])
                except MatchmakingQueue.DoesNotExist:
                    is_expired = True
                    invite_status = 'expired'
            
            msg_data.append({
                'id': msg.id,
                'sender_id': msg.sender_id,
                'text': msg.text,
                'time': msg.time.strftime('%H:%M'),
                'is_invite': msg.is_invite,
                'challenge_id': msg.challenge_id,
                'is_expired': is_expired,
                'invite_status': invite_status
            })
            
        return JsonResponse({'success': True, 'messages': msg_data, 'friend_name': friend.username})
    except User.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)


@csrf_protect
def respond_friend_request(request, message_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
        
    try:
        data = json.loads(request.body)
        action = data.get('action')
        
        message = Message.objects.get(id=message_id, recipient=request.user, is_friend_request=True)
        
        if action == 'accept':
            ensure_mutual_friendship(request.user, message.sender)
            message.delete()
            return JsonResponse({'success': True})
        elif action == 'decline':
            message.delete()
            return JsonResponse({'success': True})
            
        return JsonResponse({'error': 'Invalid action'}, status=400)
    except Message.DoesNotExist:
        return JsonResponse({'error': 'So\'rov topilmadi'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=400)

@csrf_protect
def send_game_message(request, game_id):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Not authenticated'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    
    try:
        data = json.loads(request.body)
        text = data.get('text', '').strip()
        if not text:
            return JsonResponse({'error': 'Empty message'}, status=400)
            
        multiplayer_entry, game = get_multiplayer_for_user(game_id, request.user)
        if not multiplayer_entry:
            return JsonResponse({'error': 'Game not found'}, status=404)
            
        Message.objects.create(
            sender=request.user,
            game=game,
            text=text
        )
        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


def analyze_game(request):
    return render(request, 'chess/analyze-game.html')

@csrf_exempt
def analyze_move(request):
    """
    Analyzes a position using Stockfish.
    Returns: { score, numeric_score, quality, best_move }
    """
    try:
        data = json.loads(request.body)
        fen = data.get('fen')
        
        if not fen:
            return JsonResponse({'error': 'No FEN provided'}, status=400)
            
        with chess.engine.SimpleEngine.popen_uci(settings.STOCKFISH_PATH) as engine:
            board = chess.Board(fen)
            result = engine.analyse(board, chess.engine.Limit(time=0.1))
            score = result['score'].white()
            best_move = result['pv'][0].uci() if 'pv' in result else None
            
            if score.is_mate():
                score_val = f"M{score.mate()}"
                numeric_score = 10000 if score.mate() > 0 else -10000
            else:
                score_val = round(score.score() / 100, 2)
                numeric_score = score.score()

            prev_score = data.get('prev_score', 0)
            diff = numeric_score - prev_score
            was_white_turn = not board.turn # board.turn is side to move NOW
            
            quality = "Good"
            if was_white_turn:
                if diff < -300: quality = "Blunder"
                elif diff < -100: quality = "Mistake"
                elif diff < -50: quality = "Inaccuracy"
                elif diff > -10: quality = "Best"
            else:
                if diff > 300: quality = "Blunder"
                elif diff > 100: quality = "Mistake"
                elif diff > 50: quality = "Inaccuracy"
                elif diff < 10: quality = "Best"

            return JsonResponse({
                'score': score_val,
                'numeric_score': numeric_score,
                'quality': quality,
                'best_move': best_move
            })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
