from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
import os

def profile_photo_upload_path(instance, filename):
    _, ext = os.path.splitext(filename)
    return f'avatars/user_{instance.id}{ext.lower()}'

class UserManager(BaseUserManager):
    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('The Username field must be set')
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(username, password, **extra_fields)

class User(AbstractBaseUser, PermissionsMixin):
    username = models.CharField(max_length=150, unique=True)
    rating = models.IntegerField(default=1000)
    profilephoto = models.ImageField(upload_to=profile_photo_upload_path, blank=True, null=True)
    joinedtime = models.DateTimeField(auto_now_add=True)
    lastonline = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    
    board_theme = models.CharField(max_length=20, default='classic')
    sound_enabled = models.BooleanField(default=True)
    notifications_enabled = models.BooleanField(default=True)
    ui_mode = models.CharField(max_length=10, default='dark')

    objects = UserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    def __str__(self):
        return self.username

class Game(models.Model):
    whites = models.ForeignKey(User, on_delete=models.CASCADE, related_name='white_games')
    blacks = models.ForeignKey(User, on_delete=models.CASCADE, related_name='black_games')
    winner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='won_games')
    startedtime = models.DateTimeField(auto_now_add=True)
    duration = models.IntegerField(help_text='Duration in seconds', null=True, blank=True)

    def __str__(self):
        return f"Game {self.id}: {self.whites} vs {self.blacks}"

class Message(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='messages', null=True, blank=True)
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages', null=True, blank=True)
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_messages', null=True, blank=True)
    time = models.DateTimeField(auto_now_add=True)
    text = models.TextField()
    is_invite = models.BooleanField(default=False)
    is_friend_request = models.BooleanField(default=False)
    is_system = models.BooleanField(default=False)
    challenge_id = models.IntegerField(null=True, blank=True)
    game = models.ForeignKey('Game', on_delete=models.CASCADE, related_name='game_messages', null=True, blank=True)

    def __str__(self):
        return f"Message at {self.time}: {self.text[:50]}"

class Desk(models.Model):
    game = models.ForeignKey('Game', on_delete=models.CASCADE, related_name='desk_moves', null=True, blank=True)
    movefrom = models.CharField(max_length=10)
    moveto = models.CharField(max_length=10)
    movetime = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.movefrom}->{self.moveto} @ {self.movetime}"


class Friendship(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='friend_links')
    friend = models.ForeignKey(User, on_delete=models.CASCADE, related_name='friended_by_links')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'friend')
        ordering = ['friend__username']

    def __str__(self):
        return f"{self.user} -> {self.friend}"


class MatchmakingQueue(models.Model):
    MODE_PUBLIC = 'public'
    MODE_FRIEND = 'friend'
    MODE_CHOICES = [
        (MODE_PUBLIC, 'Public'),
        (MODE_FRIEND, 'Friend'),
    ]

    STATUS_SEARCHING = 'searching'
    STATUS_MATCHED = 'matched'
    STATUS_CANCELLED = 'cancelled'
    STATUS_EXPIRED = 'expired'
    STATUS_CHOICES = [
        (STATUS_SEARCHING, 'Searching'),
        (STATUS_MATCHED, 'Matched'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_EXPIRED, 'Expired'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='matchmaking_entries')
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=MODE_PUBLIC)
    time_control_seconds = models.IntegerField(default=600)
    target_friend = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='friend_match_requests',
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_SEARCHING)
    matched_game = models.ForeignKey(
        Game,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='queue_entries',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.user} [{self.mode}] {self.time_control_seconds}s"


class MultiplayerGame(models.Model):
    STATUS_WAITING = 'waiting'
    STATUS_ACTIVE = 'active'
    STATUS_FINISHED = 'finished'
    STATUS_CHOICES = [
        (STATUS_WAITING, 'Waiting'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_FINISHED, 'Finished'),
    ]

    game = models.OneToOneField(Game, on_delete=models.CASCADE, related_name='multiplayer')
    is_rated = models.BooleanField(default=True)
    time_control_seconds = models.IntegerField(default=600)
    current_fen = models.CharField(
        max_length=120,
        default='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    )
    turn = models.CharField(max_length=1, default='w')
    white_time_remaining = models.IntegerField(null=True, blank=True)
    black_time_remaining = models.IntegerField(null=True, blank=True)
    last_move_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_WAITING)
    result = models.CharField(max_length=20, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Multiplayer {self.game_id}"
