import uuid
from .logger import logger
from .maps import property_map, field_map
from .records import Record
from .utils import now


class Space(Record):

    _table = "space"

    child_list_key = "pages"

    name = field_map("name")
    domain = field_map("domain")
    icon = field_map("icon")

    @property
    def pages(self):
        # The page list includes pages the current user might not have permissions on, so it's slow to query.
        # Instead, we just filter for pages with the space as the parent.
        return self._client.search_pages_with_parent(self.id)

    @property
    def users(self):
        user_ids = [permission["user_id"] for permission in self.get("permissions")]
        self._client.refresh_records(notion_user=user_ids)
        return [self._client.get_user(user_id) for user_id in user_ids]

    def _str_fields(self):
        return super()._str_fields() + ["name", "domain"]

    def add_page(self, title, type="page", shared=False):
        assert type in [
            "page",
            "collection_view_page",
        ], "'type' must be one of 'page' or 'collection_view_page'"
        if shared:
            permissions = [{"role": "editor", "type": "space_permission"}]
        else:
            permissions = [
                {
                    "role": "editor",
                    "type": "user_permission",
                    "user_id": self._client.current_user.id,
                }
            ]
        page_id = self._client.create_record(
            "block", self, type=type, permissions=permissions
        )
        page = self._client.get_block(page_id)
        page.title = title
        return page

    def add_member(self, email, role="editor", membership_type="owner"):
        """
        Add a member to the space.
        role: "editor", "read_only"
        membership_type: "owner" (admin), "member" (if supported by plan)
        """
        # Step 1: Create email user / get ID
        user_response = self._client.post(
            "createEmailUser",
            {
                "email": email,
                "preferredLocale": "en-US",
                "preferredLocaleOrigin": "inferred_from_inviter",
            },
        ).json()
        invitee_id = user_response["userId"]
        inviter_id = self._client.current_user.id
        space_id = self.id
        invite_id = str(uuid.uuid4())

        # Step 2: Build operations
        operations = [
            # Create invite
            {
                "pointer": {"table": "invite", "id": invite_id, "spaceId": space_id},
                "path": [],
                "command": "update",
                "args": {
                    "id": invite_id,
                    "version": 1,
                    "space_id": space_id,
                    "target_id": space_id,
                    "target_table": "space",
                    "inviter_id": inviter_id,
                    "inviter_table": "notion_user",
                    "invitee_id": invitee_id,
                    "invitee_table_or_group": "notion_user",
                    "message": "",
                    "created_time": now(),
                    "attributes": {
                        "permission": {
                            "type": "user_permission",
                            "role": role,
                            "user_id": invitee_id,
                            "invite_id": invite_id,
                        },
                        "origin_type": "space_switcher_invite_button",
                    },
                },
            },
            # Add to space_user
            {
                "pointer": {
                    "table": "space_user",
                    "id": f"{invitee_id}|{space_id}",
                    "spaceId": space_id,
                },
                "path": [],
                "command": "set",
                "args": {
                    "id": f"{invitee_id}|{space_id}",
                    "user_id": invitee_id,
                    "space_id": space_id,
                    "membership_type": membership_type,
                    "version": 1,
                },
            },
        ]

        # Step 3: Save transaction
        transaction = {
            "id": str(uuid.uuid4()),
            "debug": {"userAction": "permissionsActions.saveSpaceActors"},
            "operations": operations,
        }

        self._client.post(
            "saveTransactionsMain",
            {"requestId": str(uuid.uuid4()), "transactions": [transaction]},
        )
        return invitee_id
