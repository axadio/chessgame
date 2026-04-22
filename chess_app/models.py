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
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='messages')
    time = models.DateTimeField(auto_now_add=True)
    text = models.TextField()

    def __str__(self):
        return f"Message from {self.user.username} at {self.time}: {self.text[:50]}"

class Desk(models.Model):
    game = models.ForeignKey('Game', on_delete=models.CASCADE, related_name='desk_moves', null=True, blank=True)
    movefrom = models.CharField(max_length=10)
    moveto = models.CharField(max_length=10)
    movetime = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.movefrom}->{self.moveto} @ {self.movetime}"
