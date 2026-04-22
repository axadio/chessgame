import chess
import json
import random
from django.contrib.auth import authenticate, login, logout
from django.contrib.sessions.models import Session
from django.http import JsonResponse, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect

import csv
import io
import qrcode
from io import BytesIO
import base64

from .models import User, Message, Game, Desk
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
        if username and password and not User.objects.filter(username=username).exists():
            user = User.objects.create_user(username=username, password=password)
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
        except:
            continue

    # Faqat mavjud bo'lgan foydalanuvchilarni hisoblash
    online_users = User.objects.filter(id__in=online_user_ids).count()

    context = {
        "online_count": online_users,
        # Game engine qo'shilganda real active game count bilan almashtiriladi.
        "in_game_count": 0,
        "avatar_url": request.user.profilephoto.url if request.user.profilephoto else None,
        "user_rating": request.user.rating,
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
            opponent.rating = 1200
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

    ai_user, _ = User.objects.get_or_create(username='AI_Bot', defaults={'rating': 1200, 'is_active': False})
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


def calculate_rating_change(profile, game_result, moves_count, blunders=0, good_moves=0):
    """
    Rating calculation based on game result and performance
    
    game_result: 'win', 'loss', 'draw'
    moves_count: total moves in the game
    blunders: number of blunders made
    good_moves: number of good moves made
    """
    base_rating = profile.rating
    
    if game_result == 'win':
        # Quick win bonus: 900 + (1000/moves_count)
        quick_win_bonus = 900 + (1000 / max(moves_count, 1))
        
        # Performance rating: 256 / (rounds_won * blunders) + 128 / good_moves
        # rounds_won approximated as moves_count / 2
        rounds_won = max(moves_count // 2, 1)
        performance_rating = 256 / (rounds_won * max(blunders, 1)) + 128 / max(good_moves, 1)
        
        rating_change = min(quick_win_bonus + performance_rating, 100)  # Cap at +100
        
    elif game_result == 'loss':
        # Loss penalty
        rating_change = -max(10, base_rating * 0.05)  # -5% of current rating, min -10
        
    else:  # draw
        rating_change = 0
    
    return rating_change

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
        if request.FILES.get("avatar"):
            request.user.profilephoto = request.FILES["avatar"]
            request.user.save()

        language = request.POST.get("language")
        if language in ['uz', 'en', 'ru']:
            # Tilni saqlash, lekin modelda yo'q, balki session yoki keyinroq
            request.session['language'] = language

        old_password = request.POST.get("old_password")
        new_password = request.POST.get("new_password")
        confirm_password = request.POST.get("confirm_password")
        if old_password and new_password and confirm_password:
            if request.user.check_password(old_password):
                if new_password == confirm_password:
                    request.user.set_password(new_password)
                    request.user.save()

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

    user_messages = Message.objects.filter(user=request.user).order_by('-time')
    
    context = {
        'messages': user_messages,
        'avatar_url': request.user.profilephoto.url if request.user.profilephoto else None,
        'user_rating': request.user.rating,
    }
    return render(request, 'chess/messages.html', context)