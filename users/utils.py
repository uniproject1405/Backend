
def is_profile_complete(profile):
    if not profile:
        return False

    user = profile.user

    # Username is mandatory for every user
    if not user.username or not user.username.strip():
        return False

    # Name is mandatory
    if not profile.name or not profile.name.strip():
        return False

    # Job title is mandatory
    if not profile.job_title or not profile.job_title.strip():
        return False

    # At least one profile skill is mandatory
    if not profile.skills.exists():
        return False

    # Mentoring skills are mandatory only when mentoring is enabled
    if profile.open_to_mentoring:
        if not profile.mentoring_skills.exists():
            return False

    return True
