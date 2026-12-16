def product_visible(user, product):
    """Approved pieces are public; drafts need the creator, current owner or an admin."""
    return bool(
        product.is_approved
        or (
            user.is_authenticated
            and (user.is_admin or user.pk in (product.creator_id, product.current_owner_id))
        )
    )
