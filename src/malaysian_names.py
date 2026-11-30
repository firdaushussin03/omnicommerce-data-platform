from faker.providers import BaseProvider


class MalaysianNameProvider(BaseProvider):

    MALAY_MALE_NAMES = (
        "Muhammad Hakim", "Ahmad Danish",
        "Muhammad Amir", "Aiman",
        "Haziq", "Syafiq", "Farhan",
        "Muhammad Irfan", "Azim", "Hafiz",
    )

    MALAY_FEMALE_NAMES = (
        "Nur Aisyah", "Nur Amira",
        "Siti Hajar", "Nur Izzati",
        "Ain Syuhada", "Farah",
        "Nur Balqis", "Siti Sarah",
        "Nur Syafiqah", "Maisarah",
    )

    MALAY_FATHER_NAMES = (
        "Abdullah", "Rahman", "Ismail",
        "Hassan", "Ahmad", "Ibrahim",
        "Yusof", "Azman", "Roslan",
        "Zulkifli", "Hamid", "Osman",
    )

    CHINESE_SURNAMES = (
        "Tan", "Lim", "Lee", "Wong",
        "Ng", "Chan", "Goh", "Ong",
        "Chong", "Teoh", "Liew", "Yap",
    )

    CHINESE_GIVEN_NAMES = (
        "Wei Jie", "Xin Yi", "Jia Hui",
        "Jun Hao", "Mei Ling", "Zi Xuan",
        "Hui Min", "Kai Wen", "Yi Xuan",
        "Wen Hao", "Li Ying", "Zhi Hao",
    )

    INDIAN_MALE_NAMES = (
        "Arjun", "Karthik", "Prakash",
        "Vijay", "Suresh", "Dinesh",
        "Ashwin", "Ramesh", "Naveen",
    )

    INDIAN_FEMALE_NAMES = (
        "Priya", "Anjali", "Kavitha",
        "Divya", "Meena", "Shalini",
        "Revathi", "Deepa", "Lakshmi",
    )

    INDIAN_FATHER_NAMES = (
        "Kumar", "Rajan", "Maniam",
        "Subramaniam", "Ravi", "Krishnan",
        "Murugan", "Sundaram",
    )

    IBAN_GIVEN_NAMES = (
        "Lina", "Janting", "Kumang",
        "Bujang", "Laja", "Sally",
        "Jalong", "Layang", "Grace",
    )

    IBAN_PARENT_NAMES = (
        "Jalong", "Bujang", "Laja",
        "Jantan", "Layang", "Nyambong",
    )

    def malaysian_name(self) -> str:

        name_style = self.random_element(
            ("malay", "chinese", "indian", "iban")
        )

        if name_style == "malay":

            gender = self.random_element(("male", "female"))

            father_name = self.random_element(
                self.MALAY_FATHER_NAMES
            )

            if gender == "male":

                first_name = self.random_element(
                    self.MALAY_MALE_NAMES
                )

                return f"{first_name} bin {father_name}"

            first_name = self.random_element(
                self.MALAY_FEMALE_NAMES
            )

            return f"{first_name} binti {father_name}"

        if name_style == "chinese":

            surname = self.random_element(
                self.CHINESE_SURNAMES
            )

            given_name = self.random_element(
                self.CHINESE_GIVEN_NAMES
            )

            return f"{surname} {given_name}"

        if name_style == "indian":

            gender = self.random_element(("male", "female"))

            father_name = self.random_element(
                self.INDIAN_FATHER_NAMES
            )

            if gender == "male":

                first_name = self.random_element(
                    self.INDIAN_MALE_NAMES
                )

                return f"{first_name} a/l {father_name}"

            first_name = self.random_element(
                self.INDIAN_FEMALE_NAMES
            )

            return f"{first_name} a/p {father_name}"

        given_name = self.random_element(
            self.IBAN_GIVEN_NAMES
        )

        parent_name = self.random_element(
            self.IBAN_PARENT_NAMES
        )

        return f"{given_name} anak {parent_name}"