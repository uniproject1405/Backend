from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from projects.models import Project
from .models import Conversation, Message, UserBlock, GroupInvitation
from .serializers import (
    ConversationListSerializer,
    MessageSerializer,
    CreateConversationSerializer,
    SendMessageSerializer,
    CreateGroupSerializer,
    InviteToGroupSerializer,
)

User = get_user_model()


class ConversationListView(APIView):
    """
    List user's conversations or start/retrieve an existing negotiation thread.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        has_visible_messages = Message.objects.filter(
            conversation=OuterRef('pk')
        ).exclude(deleted_by=request.user)

        pending_invite = GroupInvitation.objects.filter(
            conversation=OuterRef('pk'),
            invitee=request.user,
            status='pending',
        )

        conversations = (
            Conversation.objects
            .annotate(
                has_messages=Exists(has_visible_messages),
                has_pending_invite=Exists(pending_invite),
            )
            .filter(
                (Q(participants=request.user) & (Q(has_messages=True) | Q(is_group=True))) |
                Q(has_pending_invite=True)
            )
            .exclude(hidden_by=request.user)
            .prefetch_related('participants', 'messages', 'project', 'invitations')
            .distinct()
            .order_by('-updated_at')
        )
        serializer = ConversationListSerializer(conversations, many=True, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CreateConversationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        recipient_id = serializer.validated_data['recipient_id']
        project_id = serializer.validated_data.get('project_id')

        recipient = User.objects.get(id=recipient_id)
        project = Project.objects.filter(id=project_id).first() if project_id else None

        is_blocked = UserBlock.objects.filter(
            Q(blocker=request.user, blocked=recipient) |
            Q(blocker=recipient, blocked=request.user)
        ).exists()
        if is_blocked:
            return Response(
                {"detail": "امکان شروع مکالمه با این کاربر وجود ندارد."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qs = Conversation.objects.filter(
            is_group=False,
            participants=request.user,
        ).filter(participants=recipient)

        if project:
            conversation = qs.filter(project=project).first()
        else:
            conversation = qs.first()

        created = False
        if not conversation:
            conversation = Conversation.objects.create(project=project)
            conversation.participants.add(request.user, recipient)
            created = True

        data = ConversationListSerializer(conversation, context={'request': request}).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ConversationDetailView(APIView):
    """
    Retrieve single conversation metadata or delete conversation.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        conversation = get_object_or_404(
            Conversation.objects.prefetch_related('participants', 'messages', 'project'),
            id=pk,
            participants=request.user,
        )
        serializer = ConversationListSerializer(conversation, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        conversation = get_object_or_404(
            Conversation,
            id=pk,
            participants=request.user,
        )
        scope = request.query_params.get('scope', 'me')

        if scope == 'everyone':
            conversation.delete()
            return Response({"status": "deleted_for_everyone"}, status=status.HTTP_200_OK)

        message_ids = conversation.messages.values_list('id', flat=True)
        request.user.deleted_messages.add(*message_ids)
        conversation.hidden_by.add(request.user)
        return Response({"status": "deleted_for_me"}, status=status.HTTP_200_OK)


class MessageListCreateView(APIView):
    """
    List messages in a conversation and send a new message.
    Automatically marks incoming messages as read when listed.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, conversation_id):
        conversation = get_object_or_404(
            Conversation,
            id=conversation_id,
            participants=request.user,
        )

        conversation.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)

        messages = (
            conversation.messages
            .exclude(deleted_by=request.user)
            .select_related('sender')
            .order_by('created_at')
        )
        serializer = MessageSerializer(messages, many=True, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request, conversation_id):
        conversation = get_object_or_404(
            Conversation,
            id=conversation_id,
            participants=request.user,
        )

        other_user = conversation.participants.exclude(id=request.user.id).first()
        if other_user:
            is_blocked = UserBlock.objects.filter(
                Q(blocker=request.user, blocked=other_user) |
                Q(blocker=other_user, blocked=request.user)
            ).exists()
            if is_blocked:
                return Response(
                    {"detail": "امکان ارسال پیام وجود ندارد. یکی از طرفین مسدود شده است."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        serializer = SendMessageSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        message = Message.objects.create(
            conversation=conversation,
            sender=request.user,
            content=serializer.validated_data['content'],
        )

        conversation.hidden_by.clear()
        conversation.save()

        msg_data = MessageSerializer(message, context={'request': request}).data
        return Response(msg_data, status=status.HTTP_201_CREATED)


class MessageDeleteView(APIView):
    """
    Delete a message for current user (?scope=me) or both participants (?scope=everyone).
    """
    permission_classes = [IsAuthenticated]

    def delete(self, request, conversation_id, message_id):
        conversation = get_object_or_404(
            Conversation,
            id=conversation_id,
            participants=request.user,
        )
        message = get_object_or_404(
            Message,
            id=message_id,
            conversation=conversation,
        )
        scope = request.query_params.get('scope', 'me')

        if scope == 'everyone':
            if message.sender_id != request.user.id:
                return Response(
                    {"detail": "فقط فرستنده می‌تواند پیام را برای همه حذف کند."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            msg_id = message.id
            message.delete()
            return Response({"status": "deleted_for_everyone", "id": msg_id}, status=status.HTTP_200_OK)

        message.deleted_by.add(request.user)
        return Response({"status": "deleted_for_me", "id": message.id}, status=status.HTTP_200_OK)


class MarkMessagesReadView(APIView):
    """
    Mark all unread messages in a conversation as read.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        conversation = get_object_or_404(
            Conversation,
            id=conversation_id,
            participants=request.user,
        )
        updated_count = conversation.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)
        return Response({"status": "success", "marked_read": updated_count}, status=status.HTTP_200_OK)


class TotalUnreadCountView(APIView):
    """
    Get total unread messages count for navbar / tab badge.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        unread_count = (
            Message.objects
            .filter(conversation__participants=request.user, is_read=False)
            .exclude(sender=request.user)
            .exclude(deleted_by=request.user)
            .exclude(conversation__hidden_by=request.user)
            .exclude(conversation__muted_by=request.user)
            .count()
        )
        return Response({"unread_count": unread_count}, status=status.HTTP_200_OK)



class BlockUserView(APIView):
    """
    Block or unblock a user.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, user_id):
        target = get_object_or_404(User, id=user_id, is_active=True)
        if target.id == request.user.id:
            return Response(
                {"detail": "نمی‌توانید خودتان را مسدود کنید."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        UserBlock.objects.get_or_create(blocker=request.user, blocked=target)
        return Response({"status": "blocked", "user_id": target.id}, status=status.HTTP_200_OK)

    def delete(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        UserBlock.objects.filter(blocker=request.user, blocked=target).delete()
        return Response({"status": "unblocked", "user_id": target.id}, status=status.HTTP_200_OK)

class GroupCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CreateGroupSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        group = Conversation.objects.create(
            is_group=True,
            title=serializer.validated_data['title'],
            max_members=serializer.validated_data.get('max_members', 5000),
            avatar=serializer.validated_data.get('avatar'),
            creator=request.user,
        )
        group.participants.add(request.user)
        data = ConversationListSerializer(group, context={'request': request}).data
        return Response(data, status=status.HTTP_201_CREATED)


class GroupInviteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        group = get_object_or_404(Conversation, id=conversation_id, is_group=True, participants=request.user)
        is_allowed = group.creator_id == request.user.id or group.admins.filter(id=request.user.id).exists()
        if not is_allowed:
            return Response({"detail": "فقط مدیر یا ادمین‌های گروه می‌توانند عضو جدید دعوت کنند."}, status=status.HTTP_403_FORBIDDEN)

        serializer = InviteToGroupSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        username = serializer.validated_data['username']
        invitee = User.objects.filter(username__iexact=username, is_active=True).first()
        if not invitee:
            return Response({"detail": "کاربری با این نام کاربری پیدا نشد."}, status=status.HTTP_404_NOT_FOUND)

        if group.participants.filter(id=invitee.id).exists():
            return Response({"detail": "این کاربر هم‌اکنون عضو گروه است."}, status=status.HTTP_400_BAD_REQUEST)

        if group.participants.count() >= group.max_members:
            return Response({"detail": "ظرفیت گروه تکمیل است."}, status=status.HTTP_400_BAD_REQUEST)

        if GroupInvitation.objects.filter(conversation=group, invitee=invitee, status='pending').exists():
            return Response({"detail": "برای این کاربر قبلاً دعوت‌نامه ارسال شده است."}, status=status.HTTP_400_BAD_REQUEST)

        group.hidden_by.remove(invitee)

        inv = GroupInvitation.objects.create(
            conversation=group,
            inviter=request.user,
            invitee=invitee,
            status='pending',
        )
        return Response({"status": "invited", "invitation_id": inv.id, "username": invitee.username}, status=status.HTTP_201_CREATED)


class GroupInvitationRespondView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, invitation_id):
        inv = get_object_or_404(GroupInvitation, id=invitation_id, invitee=request.user, status='pending')
        action = request.data.get('action')  # 'accept' or 'decline'

        group = inv.conversation
        if action == 'accept':
            if group.participants.count() >= group.max_members:
                return Response({"detail": "ظرفیت گروه تکمیل است."}, status=status.HTTP_400_BAD_REQUEST)
            inv.status = 'accepted'
            inv.save()
            group.participants.add(request.user)
            group.hidden_by.remove(request.user)
            data = ConversationListSerializer(group, context={'request': request}).data
            return Response({"status": "accepted", "conversation": data}, status=status.HTTP_200_OK)

        elif action == 'decline':
            inv.status = 'declined'
            inv.save()
            group.hidden_by.add(request.user)
            return Response({"status": "declined", "conversation_id": group.id}, status=status.HTTP_200_OK)

        return Response({"detail": "عملیات نامعتبر است (accept یا decline)."}, status=status.HTTP_400_BAD_REQUEST)


class GroupLeaveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        group = get_object_or_404(Conversation, id=conversation_id, is_group=True, participants=request.user)
        group.admins.remove(request.user)
        group.participants.remove(request.user)
        group.hidden_by.add(request.user)
        return Response({"status": "left", "conversation_id": group.id}, status=status.HTTP_200_OK)

class ConversationMuteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id):
        conv = get_object_or_404(Conversation, id=conversation_id, participants=request.user)
        conv.muted_by.add(request.user)
        return Response({"status": "muted", "is_muted": True}, status=status.HTTP_200_OK)

    def delete(self, request, conversation_id):
        conv = get_object_or_404(Conversation, id=conversation_id, participants=request.user)
        conv.muted_by.remove(request.user)
        return Response({"status": "unmuted", "is_muted": False}, status=status.HTTP_200_OK)


class GroupRemoveMemberView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id, user_id):
        group = get_object_or_404(Conversation, id=conversation_id, is_group=True, participants=request.user)
        is_allowed = group.creator_id == request.user.id or group.admins.filter(id=request.user.id).exists()
        if not is_allowed:
            return Response({"detail": "فقط مدیر یا ادمین‌های گروه می‌توانند عضو حذف کنند."}, status=status.HTTP_403_FORBIDDEN)

        if user_id == group.creator_id:
            return Response({"detail": "مدیر گروه را نمی‌توان حذف کرد."}, status=status.HTTP_403_FORBIDDEN)

        target = get_object_or_404(User, id=user_id)
        if not group.participants.filter(id=target.id).exists():
            return Response({"detail": "این کاربر عضو گروه نیست."}, status=status.HTTP_404_NOT_FOUND)

        group.admins.remove(target)
        group.participants.remove(target)
        group.hidden_by.add(target)
        return Response({"status": "removed", "user_id": target.id}, status=status.HTTP_200_OK)


class GroupToggleAdminView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, conversation_id, user_id):
        group = get_object_or_404(Conversation, id=conversation_id, is_group=True, participants=request.user)
        if group.creator_id != request.user.id:
            return Response({"detail": "فقط مدیر گروه می‌تواند ادمین‌ها را مدیریت کند."}, status=status.HTTP_403_FORBIDDEN)

        if user_id == group.creator_id:
            return Response({"detail": "سازنده گروه همواره مدیر گروه است."}, status=status.HTTP_400_BAD_REQUEST)

        target = get_object_or_404(User, id=user_id)
        if not group.participants.filter(id=target.id).exists():
            return Response({"detail": "این کاربر عضو گروه نیست."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action")  # 'promote' or 'demote'
        if action == "demote":
            group.admins.remove(target)
            return Response({"status": "demoted", "is_admin": False}, status=status.HTTP_200_OK)
        else:
            group.admins.add(target)
            return Response({"status": "promoted", "is_admin": True}, status=status.HTTP_200_OK)
