from rest_framework import serializers
from django.contrib.auth import get_user_model
from projects.models import Project
from .models import Conversation, Message, UserBlock, GroupInvitation

User = get_user_model()
DELETED_USER_DATA = {
    'id': None,
    'username': 'deleted_user',
    'email': '',
    'display_name': 'کاربر حذف شده',
    'avatar_display': None,
    'public_id': None,
}


class ParticipantSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()
    avatar_display = serializers.SerializerMethodField()
    public_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'display_name',
            'avatar_display',
            'public_id',
        ]

    def get_public_id(self, obj):
        profile = getattr(obj, 'profile', None)
        return str(profile.public_id) if profile else None

    def get_display_name(self, obj):
        profile = getattr(obj, 'profile', None)
        if profile and profile.name:
            return profile.name
        first_last = f"{obj.first_name} {obj.last_name}".strip()
        return first_last or obj.username

    def get_avatar_display(self, obj):
        profile = getattr(obj, 'profile', None)
        if profile and profile.avatar:
            request = self.context.get('request')
            return request.build_absolute_uri(profile.avatar.url) if request else profile.avatar.url
        if hasattr(obj, 'google_profile') and obj.google_profile.picture:
            return obj.google_profile.picture
        return None


class ChatProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ['id', 'title', 'status']


class MessageSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ['id', 'conversation', 'sender', 'content', 'is_read', 'is_mine', 'created_at']
        read_only_fields = ['id', 'conversation', 'sender', 'is_mine', 'created_at']

    def get_sender(self, obj):
        if obj.sender is None:
            return DELETED_USER_DATA
        return ParticipantSerializer(obj.sender, context=self.context).data

    def get_is_mine(self, obj):
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return obj.sender_id == request.user.id
        return False


class ConversationListSerializer(serializers.ModelSerializer):
    other_participant = serializers.SerializerMethodField()
    project = ChatProjectSerializer(read_only=True)
    last_message = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()
    is_blocked_by_me = serializers.SerializerMethodField()
    has_blocked_me = serializers.SerializerMethodField()

    # Group fields
    avatar_url = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    members = serializers.SerializerMethodField()
    my_invitation = serializers.SerializerMethodField()
    is_member = serializers.SerializerMethodField()

    is_muted = serializers.SerializerMethodField()
    is_creator = serializers.SerializerMethodField()
    is_admin = serializers.SerializerMethodField()
    admin_ids = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            'id',
            'is_group',
            'title',
            'avatar_url',
            'creator',
            'admin_ids',
            'is_creator',
            'is_admin',
            'is_muted',
            'max_members',
            'member_count',
            'members',
            'is_member',
            'my_invitation',
            'other_participant',
            'project',
            'last_message',
            'unread_count',
            'is_blocked_by_me',
            'has_blocked_me',
            'updated_at',
            'created_at',
        ]

    def get_is_muted(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.muted_by.filter(id=request.user.id).exists()

    def get_is_creator(self, obj):
        request = self.context.get('request')
        if not obj.is_group or not request or not request.user.is_authenticated:
            return False
        return obj.creator_id == request.user.id

    def get_is_admin(self, obj):
        request = self.context.get('request')
        if not obj.is_group or not request or not request.user.is_authenticated:
            return False
        return obj.creator_id == request.user.id or obj.admins.filter(id=request.user.id).exists()

    def get_admin_ids(self, obj):
        if not obj.is_group:
            return []
        return list(obj.admins.values_list('id', flat=True))

    def get_avatar_url(self, obj):
        if obj.avatar:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.avatar.url) if request else obj.avatar.url
        return None

    def get_member_count(self, obj):
        if not obj.is_group:
            return obj.participants.count()
        return obj.participants.count()

    def get_members(self, obj):
        if not obj.is_group:
            return []
        return ParticipantSerializer(obj.participants.all(), many=True, context=self.context).data

    def get_is_member(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.participants.filter(id=request.user.id).exists()

    def get_my_invitation(self, obj):
        request = self.context.get('request')
        if not obj.is_group or not request or not request.user.is_authenticated:
            return None
        inv = obj.invitations.filter(invitee=request.user, status='pending').first()
        if not inv:
            return None
        return {
            'id': inv.id,
            'status': inv.status,
            'inviter': (
                ParticipantSerializer(inv.inviter, context=self.context).data
                if inv.inviter
                else DELETED_USER_DATA
            ),
            'created_at': inv.created_at,
        }


    def get_is_blocked_by_me(self, obj):
        if obj.is_group:
            return False
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        other = obj.participants.exclude(id=request.user.id).first()
        if not other:
            return False
        return UserBlock.objects.filter(blocker=request.user, blocked=other).exists()

    def get_has_blocked_me(self, obj):
        if obj.is_group:
            return False
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        other = obj.participants.exclude(id=request.user.id).first()
        if not other:
            return False
        return UserBlock.objects.filter(blocker=other, blocked=request.user).exists()

    def get_other_participant(self, obj):
        if obj.is_group:
            return None
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None
        other = obj.participants.exclude(id=request.user.id).first()
        if other:
            return ParticipantSerializer(other, context=self.context).data
        # اگر در چت دونفره فقط خود کاربر باقی مانده باشد یعنی طرف مقابل حذف شده است
        return DELETED_USER_DATA

    def get_last_message(self, obj):
        request = self.context.get('request')
        qs = obj.messages.order_by('-created_at')
        if request and request.user.is_authenticated:
            qs = qs.exclude(deleted_by=request.user)
        last = qs.first()
        if last:
            return {
                'id': last.id,
                'content': last.content,
                'sender_id': last.sender_id,
                'created_at': last.created_at,
                'is_read': last.is_read,
            }
        return None

    def get_unread_count(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return 0
        return (
            obj.messages
            .filter(is_read=False)
            .exclude(sender=request.user)
            .exclude(deleted_by=request.user)
            .count()
        )


class CreateGroupSerializer(serializers.Serializer):
    title = serializers.CharField(required=True, max_length=120)
    max_members = serializers.IntegerField(required=False, min_value=2, max_value=5000, default=5000)
    avatar = serializers.ImageField(required=False, allow_null=True)

    def validate_title(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError("نام گروه نمی‌تواند خالی باشد.")
        return clean

    def validate_avatar(self, value):
        if value and value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("حداکثر حجم عکس گروه ۵ مگابایت است.")
        return value


class InviteToGroupSerializer(serializers.Serializer):
    username = serializers.CharField(required=True, max_length=150)

    def validate_username(self, value):
        return value.strip()


class CreateConversationSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(required=False)
    recipient_public_id = serializers.UUIDField(required=False)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    project_public_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        recipient_id = attrs.get('recipient_id')
        recipient_public_id = attrs.get('recipient_public_id')
        if recipient_id is None and recipient_public_id is None:
            raise serializers.ValidationError({"recipient_id": "Give recipient_id or recipient_public_id."})
        if recipient_id is None:
            recipient_id = (
                User.objects.filter(profile__public_id=recipient_public_id, is_active=True)
                .values_list('id', flat=True).first()
            )
        if recipient_id is None or not User.objects.filter(id=recipient_id, is_active=True).exists():
            raise serializers.ValidationError({"recipient_id": "Recipient user does not exist or is inactive."})

        project_id = attrs.get('project_id')
        project_public_id = attrs.get('project_public_id')
        if project_id is None and project_public_id is not None:
            project_id = Project.objects.filter(public_id=project_public_id).values_list('id', flat=True).first()
            if project_id is None:
                raise serializers.ValidationError({"project_id": "Project does not exist."})
        elif project_id is not None and not Project.objects.filter(id=project_id).exists():
            raise serializers.ValidationError({"project_id": "Project does not exist."})

        return {'recipient_id': recipient_id, 'project_id': project_id}


class SendMessageSerializer(serializers.Serializer):
    content = serializers.CharField(required=True, allow_blank=False, max_length=5000)

    def validate_content(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError("Message content cannot be blank.")
        return clean
